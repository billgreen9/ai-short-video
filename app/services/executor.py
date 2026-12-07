"""节点执行器：把一次 run 交给对应 provider 并回写产物"""
import logging
import os
import shutil

import requests

from .. import config
from ..errors import ApiError
from . import storage
from .providers import (
    ProviderError,
    image_ark,
    image_flux,
    image_minimax,
    image_qwen,
    text_ark,
    video_ark,
    video_ffmpeg,
    video_flux,
    video_minimax,
)
from .runs import resolve_run_inputs

log = logging.getLogger(__name__)

DEFAULT_IMAGE_SIZE = "640x480"
MINIMAX_ENGINE = "minimax_h3"

# 图片节点可选尺寸：按画面比例分组，只接受白名单内的尺寸
IMAGE_SIZES = {
    "16:9": [
        "256x144", "480x270", "640x360", "854x480", "960x540",
        "1280x720", "1920x1080",
    ],
    "9:16": [
        "144x256", "270x480", "360x640", "480x854", "540x960",
        "720x1280", "1080x1920",
    ],
    "1:1": [
        "320x320", "480x480", "512x512", "720x720", "1024x1024",
        "1280x1280", "1920x1920",
    ],
    "4:3": ["640x480"],
    "3:4": ["480x640"],
}

IMAGE_DEFAULT_SIZE = {
    "16:9": "854x480",
    "9:16": "480x854",
    "1:1": "480x480",
    "4:3": "640x480",
    "3:4": "480x640",
}

# 视频尺寸：分辨率档 × 画面比例（9:16 用常见像素尺寸，其余按同短边换算）
VIDEO_SIZE = {
    "480P": {
        "21:9": "1120x480",
        "16:9": "854x480",
        "4:3": "640x480",
        "1:1": "480x480",
        "3:4": "480x640",
        "9:16": "480x854",
    },
    "720P": {
        "21:9": "1680x720",
        "16:9": "1280x720",
        "4:3": "960x720",
        "1:1": "720x720",
        "3:4": "720x960",
        "9:16": "720x1280",
    },
    "1080P": {
        "21:9": "2520x1080",
        "16:9": "1920x1080",
        "4:3": "1440x1080",
        "1:1": "1080x1080",
        "3:4": "1080x1440",
        "9:16": "1080x1920",
    },
}

# 旧版 size 参数（3 档）兼容映射
LEGACY_VIDEO_SIZE = {
    "768x1344": ("9:16", "720P"),
    "1344x768": ("16:9", "720P"),
    "1024x1024": ("1:1", "720P"),
}


def _video_size(params: dict) -> tuple[str, str]:
    """按「比例 + 分辨率」推算像素尺寸，返回 (尺寸, 比例)"""
    ratio = str(params.get("ratio") or "")
    resolution = str(params.get("resolution") or "480P")
    if ratio not in VIDEO_SIZE["480P"]:
        legacy = LEGACY_VIDEO_SIZE.get(str(params.get("size") or ""))
        if legacy:
            ratio, resolution = legacy
        else:
            ratio, resolution = "9:16", "480P"
    if resolution not in VIDEO_SIZE:
        resolution = "480P"
    return VIDEO_SIZE[resolution][ratio], ratio


def _image_size(params: dict) -> str:
    """返回比例分组内的白名单尺寸；旧节点未存尺寸时使用该比例默认值。"""
    ratio = str(params.get("ratio") or "")
    size = str(params.get("size") or "")
    if ratio in IMAGE_SIZES:
        if size in IMAGE_SIZES[ratio]:
            return size
        return IMAGE_DEFAULT_SIZE[ratio]
    # 兼容只保存了 size、未保存 ratio 的节点
    if any(size in sizes for sizes in IMAGE_SIZES.values()):
        return size
    return DEFAULT_IMAGE_SIZE


def _compose_prompt(upstream_text, own_prompt) -> str:
    if isinstance(upstream_text, list):
        upstream_text = "，".join(str(part).strip() for part in upstream_text if part)
    parts = [(upstream_text or "").strip(), (own_prompt or "").strip()]
    return "，".join(part for part in parts if part)


def _work_dir(run_id: int) -> str:
    path = os.path.join(config.TMP_DIR, f"run_{run_id}")
    os.makedirs(path, exist_ok=True)
    return path


def _download(url: str, dest: str) -> str:
    try:
        with requests.get(url, stream=True, timeout=120) as response:
            response.raise_for_status()
            with open(dest, "wb") as fh:
                for chunk in response.iter_content(chunk_size=1 << 16):
                    if chunk:
                        fh.write(chunk)
    except requests.RequestException as exc:
        raise ProviderError(f"下载上游素材失败: {exc}") from exc
    return dest


def _run_image(run: dict, inputs: dict) -> tuple[dict, str]:
    params = run.get("params") or {}
    prompt = _compose_prompt(inputs.get("text"), run.get("prompt"))
    if not prompt:
        raise ProviderError("提示词为空，请填写提示词或连接文本节点")

    size = _image_size(params)
    work_dir = _work_dir(run["id"])
    out_path = os.path.join(work_dir, "image.png")

    ref_urls = inputs.get("image")
    if isinstance(ref_urls, str):
        ref_urls = [ref_urls]
    ref_urls = [url for url in (ref_urls or []) if url]

    model = str(params.get("model") or "flux")
    if model == "qwen-image2.1":
        # 本机 qwen 只支持 1 张参考图：多张时取第一张
        ref_path = (
            _download(ref_urls[0], os.path.join(work_dir, "reference.png"))
            if ref_urls
            else None
        )
        image_qwen.generate(prompt, size, out_path, ref_path=ref_path)
        provider = "qwen-image"
    elif model == "minimax_h3":
        image_minimax.generate(prompt, size, out_path, ref_urls)
        provider = "minimax"
    elif model == "volcano":
        image_ark.generate(prompt, size, out_path, ref_urls)
        provider = "ark"
    else:
        # flux 支持多张参考图做多图参考；中文提示词在 provider 内转为英文（可用节点指定的大模型）
        ref_paths = [
            _download(url, os.path.join(work_dir, f"reference_{index}.png"))
            for index, url in enumerate(ref_urls)
        ]
        image_flux.generate(
            prompt,
            size,
            out_path,
            ref_paths=ref_paths,
            llm_model=str(params.get("llmModel") or "").strip() or None,
        )
        provider = "flux"
    meta = storage.probe_media(out_path)
    uploaded = storage.upload_file(out_path)
    shutil.rmtree(work_dir, ignore_errors=True)

    return (
        {
            "kind": "image",
            "url": uploaded["url"],
            "width": meta["width"],
            "height": meta["height"],
            "prompt": prompt,
            "size": size,
            "model": model,
            "refs": len(ref_urls),
        },
        provider,
    )


def _run_video(run: dict, inputs: dict) -> tuple[dict, str]:
    params = run.get("params") or {}
    engine = str(params.get("engine") or "ffmpeg")
    if engine == MINIMAX_ENGINE:
        raise ProviderError("MiniMax H3 任务只能通过异步 worker 执行")
    prompt = _compose_prompt(inputs.get("text"), run.get("prompt"))

    image_url = inputs.get("image")
    if isinstance(image_url, list):
        image_url = next((url for url in image_url if url), None)

    duration = float(params.get("duration") or 5)
    fps = 20
    size, ratio = _video_size(params)

    work_dir = _work_dir(run["id"])
    out_path = os.path.join(work_dir, "video.mp4")
    source_path = None
    if image_url:
        source_path = _download(image_url, os.path.join(work_dir, "source.png"))

    if engine == "volcano":
        if not prompt:
            raise ProviderError("提示词为空，请填写提示词或连接文本节点")
        # 画布的 768P/2K 不是 Seedance 档位，映射到最近的合法分辨率
        resolution = {"768P": "720P", "2K": "1080P"}.get(
            str(params.get("resolution") or "480P"), str(params.get("resolution") or "480P")
        )
        if resolution not in {"480P", "720P", "1080P"}:
            resolution = "480P"
        video_ark.generate(
            prompt=prompt,
            image_path=source_path,
            out_path=out_path,
            duration=duration,
            ratio=ratio,
            resolution=resolution,
        )
        provider = "ark"
        extra = {"prompt": prompt}
    elif engine == "flux":
        if not prompt:
            raise ProviderError("提示词为空，请填写提示词或连接文本节点")
        # Flux 对英文提示词更稳定；沿用视频大模型配置做翻译
        prompt_en = text_ark.translate_with_fallback(
            prompt, str(params.get("llmModel") or "").strip() or None
        )
        video_flux.generate(
            prompt=prompt_en,
            source_path=source_path,
            out_path=out_path,
            size=size,
            duration=duration,
            fps=fps,
            work_dir=work_dir,
        )
        provider = "flux"
        extra = {"prompt": prompt}
    else:
        if not source_path:
            raise ProviderError("ffmpeg 引擎需要图片输入，请连接图片节点或上传参考图")
        motion = str(params.get("motion") or "zoom_in")
        video_ffmpeg.generate(
            image_path=source_path,
            out_path=out_path,
            motion=motion,
            duration=duration,
            fps=fps,
            size=size,
        )
        provider = "ffmpeg"
        extra = {"motion": motion}

    meta = storage.probe_media(out_path)
    uploaded = storage.upload_file(out_path)
    shutil.rmtree(work_dir, ignore_errors=True)

    output = {
        "kind": "video",
        "url": uploaded["url"],
        "width": meta["width"],
        "height": meta["height"],
        "duration": meta["duration"],
        "engine": engine,
    }
    output.update(extra)
    return output, provider


def is_minimax_run(run: dict) -> bool:
    return run.get("node_type") == "video_gen" and str(
        (run.get("params") or {}).get("engine") or ""
    ) == MINIMAX_ENGINE


def _minimax_values(run: dict, inputs: dict) -> tuple[str, list[str], int, str, str]:
    params = run.get("params") or {}
    prompt = _compose_prompt(inputs.get("text"), run.get("prompt"))
    image_urls = inputs.get("image")
    if isinstance(image_urls, str):
        image_urls = [image_urls]
    image_urls = [url for url in (image_urls or []) if url]

    try:
        raw_duration = float(params.get("duration") or 5)
    except (TypeError, ValueError) as exc:
        raise ProviderError("MiniMax H3 时长必须为 4~15 秒的整数") from exc
    if not raw_duration.is_integer():
        raise ProviderError("MiniMax H3 时长必须为 4~15 秒的整数")
    duration = int(raw_duration)
    resolution = str(params.get("resolution") or "768P").upper()
    # 画布旧的 480P/720P/1080P 参数不是 H3 档位，默认升级到 768P。
    if resolution in {"480P", "720P", "1080P"}:
        resolution = "768P"
    ratio = str(params.get("ratio") or "9:16")
    return prompt, image_urls, duration, resolution, ratio


def submit_minimax_run(run: dict) -> str:
    inputs = resolve_run_inputs(run)
    prompt, image_urls, duration, resolution, ratio = _minimax_values(run, inputs)
    return video_minimax.submit(prompt, image_urls, duration, resolution, ratio)


def query_minimax_run(run: dict) -> dict:
    return video_minimax.query(str(run["provider_task_id"]))


def complete_minimax_run(run: dict, task: dict) -> tuple[dict, str]:
    inputs = resolve_run_inputs(run)
    prompt, _, _, _, _ = _minimax_values(run, inputs)
    video_url = str((task.get("content") or {}).get("url") or "")
    work_dir = _work_dir(run["id"])
    out_path = os.path.join(work_dir, "video.mp4")
    video_minimax.download(video_url, out_path)
    meta = storage.probe_media(out_path)
    uploaded = storage.upload_file(out_path)
    shutil.rmtree(work_dir, ignore_errors=True)
    return (
        {
            "kind": "video",
            "url": uploaded["url"],
            "width": meta["width"],
            "height": meta["height"],
            "duration": meta["duration"],
            "engine": MINIMAX_ENGINE,
            "model": task.get("model") or config.MINIMAX_VIDEO_MODEL,
            "task_id": run["provider_task_id"],
            "prompt": prompt,
            "resolution": task.get("resolution"),
            "ratio": task.get("ratio"),
        },
        "minimax",
    )


def _run_timeline(run: dict, inputs: dict) -> tuple[dict, str]:
    videos = inputs.get("video") or []
    if isinstance(videos, str):
        videos = [videos]
    videos = [url for url in videos if url]
    if not videos:
        raise ProviderError("请至少连接一个视频片段")

    audio_url = inputs.get("audio")
    if isinstance(audio_url, list):
        audio_url = next((url for url in audio_url if url), None)

    work_dir = _work_dir(run["id"])
    clips = [
        _download(url, os.path.join(work_dir, f"clip_{index}.mp4"))
        for index, url in enumerate(videos)
    ]
    audio_path = (
        _download(audio_url, os.path.join(work_dir, "audio_input")) if audio_url else None
    )
    out_path = os.path.join(work_dir, "timeline.mp4")

    video_ffmpeg.concat(clips, out_path, audio_path=audio_path)
    meta = storage.probe_media(out_path)
    uploaded = storage.upload_file(out_path)
    shutil.rmtree(work_dir, ignore_errors=True)

    return (
        {
            "kind": "video",
            "url": uploaded["url"],
            "width": meta["width"],
            "height": meta["height"],
            "duration": meta["duration"],
            "clips": len(videos),
        },
        "ffmpeg",
    )


def execute_run(run: dict) -> tuple[dict, str]:
    """执行一次 run，返回 (output, provider 名称)。异常由调用方捕获。"""
    inputs = resolve_run_inputs(run)
    node_type = run["node_type"]
    if node_type == "image_gen":
        return _run_image(run, inputs)
    if node_type == "video_gen":
        return _run_video(run, inputs)
    if node_type == "timeline":
        return _run_timeline(run, inputs)
    raise ApiError("INVALID_NODE", f"节点类型 {node_type} 不支持执行", 400)
