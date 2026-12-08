"""素材交付：把每镜头成片打成剪映可直接导入的素材包。

产出 `media/{story_id}/export/v{n}/`：
- `01_{shot_id}.mp4 …` 分镜成片（含台词音频，统一目标尺寸/帧率）；
- `subtitles.srt` 按镜头时长累计的整片字幕；
- `manifest.json` 顺序、时长、角色、台词、本地路径与 URL；
- `materials.zip` 一键下载。

成片拼接仍归 render_service（自动出片链路），本模块只负责人工剪辑交付。
"""
from __future__ import annotations

import json
import logging
import shutil
import zipfile
from pathlib import Path

from sqlalchemy.orm import Session

from ..adapters.media import MediaAdapter
from ..adapters.storage import download_url, upload_file
from ..common.errors import InvalidOutput, NotFound
from ..config import settings
from ..db.models import Asset, Shot, Story
from .render_service import _latest_asset

log = logging.getLogger(__name__)


def _srt_time(sec: float) -> str:
    total_ms = int(round(max(sec, 0.0) * 1000))
    h, rem = divmod(total_ms, 3600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _clip_assets(session: Session, story: Story) -> list[tuple[Shot, Asset]]:
    pairs: list[tuple[Shot, Asset]] = []
    missing: list[str] = []
    for shot in sorted(story.shots, key=lambda x: x.sequence):
        if shot.abandoned:
            continue
        asset = _latest_asset(session, story.id, "CLIP", "shot", shot.shot_id)
        if asset is None or asset.review_status != "APPROVED":
            missing.append(shot.shot_id)
            continue
        pairs.append((shot, asset))
    if missing:
        raise InvalidOutput(f"以下镜头还没有成片，素材包中止：{', '.join(missing)}")
    return pairs


def _resolved(asset: Asset) -> str | None:
    if asset.file_path and Path(asset.file_path).exists():
        return asset.file_path
    if asset.url:
        dest = str(settings.media_root / str(asset.story_id) / "misc" / f"clip_{asset.id}.mp4")
        try:
            from ..adapters.storage import download_url

            return download_url(asset.url, dest)
        except Exception as exc:  # noqa: BLE001
            log.warning("CLIP 下载失败 asset_id=%s: %s", asset.id, exc)
    return None


def prepare_and_export(session: Session, story_id: int) -> dict:
    """「合成导出」：先补齐可静态生成的镜头成片，再打包（说话镜头缺片仍会明确报错）。"""
    from . import render_service

    render_service.render_story_clips(session, story_id, force=False)
    return export_materials(session, story_id)


def export_materials(session: Session, story_id: int) -> dict:
    """打包素材；重复导出按版本号递增，历史包留档不删。"""
    story = session.get(Story, story_id)
    if story is None:
        raise NotFound(f"故事不存在: {story_id}")
    pairs = _clip_assets(session, story)

    prev = int(((story.config or {}).get("export") or {}).get("version") or 0)
    version = prev + 1
    folder = settings.media_root / str(story_id) / "export" / f"v{version}"
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True, exist_ok=True)

    media = MediaAdapter()
    items: list[dict] = []
    entries: list[tuple[int, float, str]] = []  # (序号, 起始秒, 台词)
    cursor = 0.0
    total = 0.0

    for idx, (shot, asset) in enumerate(pairs, start=1):
        src = _resolved(asset)
        if not src:
            raise InvalidOutput(f"镜头 {shot.shot_id} 的成片文件不可用")
        name = f"{idx:02d}_{shot.shot_id}.mp4"
        shutil.copy2(src, folder / name)
        dur = media.probe_duration(str(folder / name)) or float(shot.duration_sec or 0.0)
        entries.append((idx, cursor, shot.dialogue or ""))
        cursor += dur
        total += dur
        items.append(
            {
                "index": idx,
                "shot_id": shot.shot_id,
                "sequence": shot.sequence,
                "scene_id": shot.scene_id or "",
                "speaker_id": shot.speaker_id or "",
                "dialogue": shot.dialogue or "",
                "file": name,
                "asset_id": asset.id,
                "clip_url": asset.url,
                "duration_sec": round(dur, 3),
                "start_sec": round(cursor - dur, 3),
            }
        )

    srt_lines: list[str] = []
    for i, (idx, start, text) in enumerate(entries):
        if not text.strip():
            continue
        end = entries[i + 1][1] if i + 1 < len(entries) else total
        srt_lines += [str(idx), f"{_srt_time(start)} --> {_srt_time(end)}", text.strip(), ""]
    (folder / "subtitles.srt").write_text("\n".join(srt_lines) + "\n", encoding="utf-8")

    manifest = {
        "story_id": story_id,
        "title": story.title or "",
        "export_version": version,
        "video_target": settings.video_target,
        "fps": settings.base_video_fps,
        "total_sec": round(total, 3),
        "clip_count": len(items),
        "clips": items,
    }
    (folder / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    zip_base = str(folder / "materials")
    with zipfile.ZipFile(zip_base + ".zip", "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(folder.iterdir()):
            if path.name == "materials.zip":
                continue
            zf.write(path, path.name)

    zip_url: str | None = None
    try:
        zip_url = upload_file(zip_base + ".zip", prefix=settings.asset_prefix + "export/").url
    except Exception as exc:  # noqa: BLE001  上传失败仍可本地取包
        log.warning("素材包上传 asset-store 失败，保留本地: %s", exc)

    story.config = {
        **(story.config or {}),
        "export": {
            "version": version,
            "folder": str(folder),
            "zip_path": zip_base + ".zip",
            "zip_url": zip_url,
            "manifest_url": f"/media/{story_id}/export/v{version}/manifest.json",
            "clip_count": len(items),
            "total_sec": round(total, 3),
        },
    }
    session.commit()
    log.info("素材包导出完成 story=%s v%d clips=%d", story_id, version, len(items))
    return {
        "story_id": story_id,
        "status": "READY",
        "version": version,
        "folder": str(folder),
        "zip_path": zip_base + ".zip",
        "zip_url": zip_url,
        "clip_count": len(items),
        "total_sec": round(total, 3),
    }
