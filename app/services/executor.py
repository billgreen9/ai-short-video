"""节点执行器：把一次 run 交给对应 provider 并回写产物"""
import logging
import os
import shutil

import requests

from .. import config
from ..errors import ApiError
from . import storage
from .providers import ProviderError, image_qwen, video_ffmpeg
from .runs import resolve_run_inputs

log = logging.getLogger(__name__)

DEFAULT_IMAGE_SIZE = "768x1344"

# 1K 基准尺寸，2K 整体放大一倍
RATIO_SIZE_1K = {
    "9:16": (576, 1024),
    "16:9": (1024, 576),
    "1:1": (1024, 1024),
    "3:4": (768, 1024),
    "4:3": (1024, 768),
}


def _image_size(params: dict) -> str:
    ratio = str(params.get("ratio") or "")
    if ratio in RATIO_SIZE_1K:
        width, height = RATIO_SIZE_1K[ratio]
        scale = 2 if str(params.get("quality") or "1K") == "2K" else 1
        return f"{width * scale}x{height * scale}"
    return str(params.get("size") or DEFAULT_IMAGE_SIZE)


def _compose_prompt(upstream_text: str | None, own_prompt: str | None) -> str:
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

    ref_path = None
    ref_url = inputs.get("image")
    if ref_url:
        ref_path = _download(ref_url, os.path.join(work_dir, "reference.png"))

    image_qwen.generate(prompt, size, out_path, ref_path=ref_path)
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
        },
        "qwen-image",
    )


def _run_video(run: dict, inputs: dict) -> tuple[dict, str]:
    image_url = inputs.get("image")
    if not image_url:
        raise ProviderError("缺少图片输入，请连接图片节点")

    params = run.get("params") or {}
    motion = str(params.get("motion") or "zoom_in")
    duration = float(params.get("duration") or 5)
    fps = int(params.get("fps") or 30)
    size = params.get("size")

    work_dir = _work_dir(run["id"])
    source_path = os.path.join(work_dir, "source.png")
    out_path = os.path.join(work_dir, "video.mp4")

    _download(image_url, source_path)
    video_ffmpeg.generate(
        image_path=source_path,
        out_path=out_path,
        motion=motion,
        duration=duration,
        fps=fps,
        size=str(size) if size else None,
    )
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
            "motion": motion,
        },
        "ffmpeg",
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
