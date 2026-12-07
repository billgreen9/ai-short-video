"""asset-store（SeaweedFS）上传适配；本地 media/ 仅作中转。"""
from __future__ import annotations

import logging
import mimetypes
import os
from dataclasses import dataclass

import requests

from ..common.errors import ModelError
from ..config import settings

log = logging.getLogger(__name__)


@dataclass
class UploadedAsset:
    url: str
    size: int | None = None
    content_type: str | None = None


def local_asset_path(story_id: int, asset_type: str, ref_id: str, version: int, suffix: str) -> str:
    """按 §5.8 目录约定生成本地中转路径。"""
    folder = {
        "CHARACTER": "characters",
        "SCENE": "scenes",
        "COMPOSITION": "shots",
        "BUST": "busts",
        "TALKING": "talking",
        "CLIP": "clips",
        "AUDIO": "audio",
        "FINAL": "final",
    }.get(asset_type, "misc")
    directory = settings.media_root / str(story_id) / folder / ref_id / f"v{version}"
    directory.mkdir(parents=True, exist_ok=True)
    return str(directory / suffix)


def upload_file(path: str, prefix: str | None = None) -> UploadedAsset:
    """上传到 asset-store，返回浏览器可直连地址；失败抛 ModelError。"""
    prefix = prefix or settings.asset_prefix
    content_type = mimetypes.guess_type(path)[0] or "application/octet-stream"
    url = f"{settings.asset_store_base}/api/v1/files/upload"
    try:
        with open(path, "rb") as fh:
            resp = requests.post(
                url,
                files={"file": (os.path.basename(path), fh, content_type)},
                data={"prefix": prefix},
                timeout=settings.asset_timeout,
            )
    except requests.RequestException as exc:
        raise ModelError(f"素材上传失败: {exc}") from exc

    if resp.status_code != 200:
        raise ModelError(f"素材上传失败 {resp.status_code}: {resp.text[:300]}")

    payload = resp.json()
    direct = payload.get("url") or payload.get("url2")
    if not direct:
        raise ModelError("素材上传返回缺少 url")
    return UploadedAsset(
        url=direct,
        size=payload.get("size"),
        content_type=payload.get("content_type") or content_type,
    )


def download_url(url: str, dest_path: str) -> str:
    """把远端 / 本地可访问图片下载到 dest_path，返回本地路径。"""
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    if url.startswith("/media/"):
        local = settings.media_root / url.removeprefix("/media/")
        if local.exists():
            return str(local)
    try:
        resp = requests.get(url, timeout=settings.asset_timeout)
        resp.raise_for_status()
        with open(dest_path, "wb") as fh:
            fh.write(resp.content)
    except requests.RequestException as exc:
        raise ModelError(f"素材下载失败: {exc}") from exc
    return dest_path
