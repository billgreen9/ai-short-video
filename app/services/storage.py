"""媒体探测与 asset-store 上传"""
import json
import mimetypes
import os
import subprocess

import requests

from .. import config
from ..errors import ApiError


def probe_media(path: str) -> dict:
    """用 ffprobe 读取宽高/时长，图片返回 duration=None。"""
    cmd = [
        config.FFPROBE_BIN,
        "-v", "error",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        path,
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except Exception as exc:  # noqa: BLE001
        raise ApiError("PROBE_FAILED", f"媒体探测失败: {exc}", 502) from exc
    if result.returncode != 0:
        raise ApiError("PROBE_FAILED", f"媒体探测失败: {result.stderr[-300:]}", 502)

    payload = json.loads(result.stdout or "{}")
    video_stream = next(
        (s for s in payload.get("streams", []) if s.get("codec_type") == "video"), None
    )
    audio_stream = next(
        (s for s in payload.get("streams", []) if s.get("codec_type") == "audio"), None
    )
    if video_stream is None and audio_stream is None:
        raise ApiError("PROBE_FAILED", "文件中没有可识别的媒体流", 502)
    stream = video_stream or audio_stream

    duration_raw = payload.get("format", {}).get("duration") or stream.get("duration")
    duration = None
    if duration_raw is not None:
        try:
            duration = round(float(duration_raw), 3)
        except (TypeError, ValueError):
            duration = None

    return {
        "width": int((video_stream or {}).get("width") or 0),
        "height": int((video_stream or {}).get("height") or 0),
        "duration": duration,
    }


def upload_file(path: str, prefix: str | None = None) -> dict:
    """上传到 asset-store，返回浏览器可直连的 access 地址。"""
    prefix = prefix or config.ASSET_UPLOAD_PREFIX
    content_type = mimetypes.guess_type(path)[0] or "application/octet-stream"
    url = f"{config.ASSET_STORE_BASE}/api/v1/files/upload"
    try:
        with open(path, "rb") as fh:
            response = requests.post(
                url,
                files={"file": (os.path.basename(path), fh, content_type)},
                data={"prefix": prefix},
                timeout=config.ASSET_UPLOAD_TIMEOUT,
            )
    except requests.RequestException as exc:
        raise ApiError("ASSET_UPLOAD_FAILED", f"素材上传失败: {exc}", 502) from exc

    if response.status_code != 200:
        raise ApiError(
            "ASSET_UPLOAD_FAILED",
            f"素材上传失败 {response.status_code}: {response.text[:300]}",
            502,
        )

    payload = response.json()
    direct = payload.get("url2") or payload.get("url")
    if not direct:
        raise ApiError("ASSET_UPLOAD_FAILED", "素材上传返回缺少 url", 502)
    return {"url": direct, "size": payload.get("size"), "content_type": payload.get("content_type")}
