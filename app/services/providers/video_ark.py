"""视频生成（volcano 引擎）：火山方舟 Seedance 异步任务"""
import base64
import logging
import mimetypes
import time

import requests

from ... import config
from . import ProviderError

log = logging.getLogger(__name__)


def _headers() -> dict:
    if not config.ARK_API_KEY:
        raise ProviderError("未配置 ARK_API_KEY（火山方舟密钥），无法使用火山引擎生成视频")
    return {
        "Authorization": f"Bearer {config.ARK_API_KEY}",
        "Content-Type": "application/json",
    }


def _image_to_data_url(path: str) -> str:
    mime = mimetypes.guess_type(path)[0] or "image/png"
    with open(path, "rb") as fh:
        return f"data:{mime};base64,{base64.b64encode(fh.read()).decode()}"


def _build_text(prompt: str, duration: float, ratio: str | None, has_image: bool) -> str:
    flags = [f"--duration {max(1, int(round(duration)))}", "--watermark false"]
    # 图生视频的输出比例跟随首帧，不允许再指定 --ratio
    if ratio and not has_image:
        flags.insert(0, f"--ratio {ratio}")
    return f"{prompt} {' '.join(flags)}"


def _error_message(payload: dict) -> str:
    error = payload.get("error") or {}
    message = error.get("message") or error.get("code")
    return message or str(payload)[:300]


def generate(
    prompt: str,
    image_path: str | None,
    out_path: str,
    duration: float,
    ratio: str | None,
    resolution: str | None = None,
) -> str:
    headers = _headers()
    tasks_url = f"{config.ARK_BASE_URL}/contents/generations/tasks"

    content: list[dict] = [
        {"type": "text", "text": _build_text(prompt, duration, ratio, bool(image_path))}
    ]
    if image_path:
        content.append(
            {
                "type": "image_url",
                "image_url": {"url": _image_to_data_url(image_path)},
                "role": "first_frame",
            }
        )

    payload = {"model": config.ARK_VIDEO_MODEL, "content": content}
    if resolution in {"480P", "720P", "1080P"}:
        payload["resolution"] = resolution.lower()
    log.info(
        "火山视频任务: model=%s image=%s resolution=%s prompt=%s",
        config.ARK_VIDEO_MODEL,
        bool(image_path),
        payload.get("resolution") or "默认",
        prompt[:80],
    )
    try:
        resp = requests.post(tasks_url, json=payload, headers=headers, timeout=60)
    except requests.RequestException as exc:
        raise ProviderError(f"火山任务创建失败: {exc}") from exc
    if resp.status_code != 200:
        raise ProviderError(f"火山任务创建失败({resp.status_code}): {_error_message(_json(resp))}")

    task_id = _json(resp).get("id")
    if not task_id:
        raise ProviderError(f"火山任务创建失败: 响应缺少 id: {resp.text[:300]}")

    deadline = time.time() + config.ARK_VIDEO_TIMEOUT
    detail_url = f"{tasks_url}/{task_id}"
    while time.time() < deadline:
        time.sleep(config.ARK_VIDEO_POLL_SECONDS)
        try:
            detail = requests.get(detail_url, headers=headers, timeout=30)
        except requests.RequestException as exc:
            raise ProviderError(f"火山任务查询失败: {exc}") from exc
        if detail.status_code != 200:
            raise ProviderError(
                f"火山任务查询失败({detail.status_code}): {_error_message(_json(detail))}"
            )
        data = _json(detail)
        status = data.get("status")
        if status == "succeeded":
            video_url = (data.get("content") or {}).get("video_url")
            if not video_url:
                raise ProviderError("火山任务完成但缺少视频地址")
            _download(video_url, out_path)
            return out_path
        if status in ("failed", "canceled"):
            raise ProviderError(f"火山视频生成失败: {_error_message(data) or status}")

    raise ProviderError(f"火山视频生成超时（{config.ARK_VIDEO_TIMEOUT}s），任务 {task_id}")


def _json(resp: requests.Response) -> dict:
    try:
        return resp.json()
    except ValueError:
        return {}


def _download(url: str, dest: str) -> None:
    try:
        with requests.get(url, stream=True, timeout=300) as response:
            response.raise_for_status()
            with open(dest, "wb") as fh:
                for chunk in response.iter_content(chunk_size=1 << 16):
                    if chunk:
                        fh.write(chunk)
    except requests.RequestException as exc:
        raise ProviderError(f"下载生成视频失败: {exc}") from exc
