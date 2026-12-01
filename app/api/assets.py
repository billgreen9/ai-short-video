"""素材上传：落临时目录 → 探测宽高时长 → 转存 asset-store"""
import os
import uuid

from fastapi import APIRouter, File, UploadFile

from .. import config
from ..errors import ApiError
from ..services.storage import probe_media, upload_file

router = APIRouter(prefix="/api", tags=["assets"])


@router.post("/assets/upload")
async def upload_asset(file: UploadFile = File(...)) -> dict:
    suffix = os.path.splitext(file.filename or "")[1].lower()
    tmp_path = os.path.join(config.TMP_DIR, f"upload_{uuid.uuid4().hex}{suffix}")

    max_bytes = config.MAX_UPLOAD_MB * 1024 * 1024
    written = 0
    try:
        with open(tmp_path, "wb") as fh:
            while chunk := await file.read(1 << 20):
                written += len(chunk)
                if written > max_bytes:
                    raise ApiError(
                        "FILE_TOO_LARGE", f"文件超过 {config.MAX_UPLOAD_MB}MB 限制", 413
                    )
                fh.write(chunk)

        meta = probe_media(tmp_path)
        uploaded = upload_file(tmp_path, prefix="canvas/uploads/")
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

    is_video = bool(meta.get("duration"))
    is_audio = (file.content_type or "").startswith("audio/")
    return {
        "url": uploaded["url"],
        "kind": "audio" if is_audio else ("video" if is_video else "image"),
        "width": meta["width"],
        "height": meta["height"],
        "duration": meta["duration"],
        "filename": file.filename,
    }
