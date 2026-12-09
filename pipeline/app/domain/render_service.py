"""逐镜头成片（由「分镜生成」页顶栏「合成导出」在 BOARDS 阶段触发）。

- 说话镜头：数字人回传的**整帧成片**已是最终 CLIP（回调时直接落库），这里只复用；
  若任务被人工跳过，退回静帧 + 配音 + 字幕兜底出片。
- 静默镜头：用镜头**主图**（current_asset_id）出静态底片（轻微运镜 + 目标时长）。
- 放弃制作的镜头跳过；拼接/导出归 export_service（素材包），这里只按镜头备片。
"""
from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy.orm import Session

from ..adapters.media import MediaAdapter
from ..adapters.storage import download_url, upload_file
from ..common.errors import NotFound
from ..config import settings
from ..db.models import Asset, Shot, Story
from . import talk_service
from .asset_service import _ensure_local, _next_version

log = logging.getLogger(__name__)


def _latest_asset(
    session: Session, story_id: int, asset_type: str, ref_type: str, ref_id: str
) -> Asset | None:
    return (
        session.query(Asset)
        .filter(
            Asset.story_id == story_id,
            Asset.asset_type == asset_type,
            Asset.ref_type == ref_type,
            Asset.ref_id == ref_id,
        )
        .order_by(Asset.version.desc())
        .first()
    )


def _media_path(story_id: int, folder: str, ref_id: str, version: int, suffix: str) -> str:
    directory = settings.media_root / str(story_id) / folder / ref_id / f"v{version}"
    directory.mkdir(parents=True, exist_ok=True)
    return str(directory / suffix)


def _local_or_download(session: Session, asset: Asset) -> str | None:
    if asset.file_path and Path(asset.file_path).exists():
        return asset.file_path
    if asset.url:
        suffix = Path(asset.url.split("?")[0]).suffix or ".mp4"
        dest = str(settings.media_root / str(asset.story_id) / "misc" / f"asset_{asset.id}{suffix}")
        try:
            return download_url(asset.url, dest)
        except Exception as exc:  # noqa: BLE001
            log.warning("资产下载失败 asset_id=%s: %s", asset.id, exc)
    return None


def _persist_clip(
    session: Session,
    *,
    story_id: int,
    shot_id: str,
    local_path: str,
    url: str | None,
    params: dict,
    source_asset_ids: list[int] | None = None,
) -> Asset:
    version = _next_version(session, story_id, "CLIP", "shot", shot_id)
    asset = Asset(
        story_id=story_id,
        asset_type="CLIP",
        ref_type="shot",
        ref_id=shot_id,
        version=version,
        file_path=local_path,
        url=url,
        model_name="ffmpeg",
        model_params=params,
        source_asset_ids=source_asset_ids or [],
        review_status="APPROVED",
    )
    session.add(asset)
    session.flush()
    return asset


def _render_one_shot(
    session: Session,
    *,
    story: Story,
    shot: Shot,
    media: MediaAdapter,
    force: bool,
) -> dict:
    if shot.abandoned:
        return {"shot_id": shot.shot_id, "status": "ABANDONED"}

    if not force:
        existing = talk_service.current_clip(session, shot)
        if existing and existing.review_status == "APPROVED":
            local = _local_or_download(session, existing)
            if local:
                return {"shot_id": shot.shot_id, "status": "READY", "reason": "reused", "clip": local}

    speaking = bool((shot.dialogue or "").strip())
    task = talk_service.latest_for_shot(session, shot) if speaking else None
    skipped = bool(task and task.status == "SKIPPED")
    if speaking and not skipped:
        # 说话镜头以数字人整帧成片为准；没回传就留空，由闸门提示，不静默出静态片
        return {"shot_id": shot.shot_id, "status": "PENDING", "reason": "waiting_talk"}

    image = session.get(Asset, shot.current_asset_id) if shot.current_asset_id else None
    if image is None:
        return {"shot_id": shot.shot_id, "status": "PENDING", "reason": "no_main_image"}
    source_image = _ensure_local(session, image)
    if not source_image:
        return {"shot_id": shot.shot_id, "status": "PENDING", "reason": "image_unavailable"}

    audio_local: str | None = None
    if skipped and shot.audio_url:
        audio_local = _media_path(story.id, "audio", shot.shot_id, 1, "voice.wav")
        if not Path(audio_local).exists():
            try:
                audio_local = download_url(shot.audio_url, audio_local)
            except Exception as exc:  # noqa: BLE001
                log.warning("镜头 %s 配音下载失败，按静音处理: %s", shot.shot_id, exc)
                audio_local = None

    duration = shot.duration_sec or shot.audio_duration_sec or settings.silent_shot_duration
    motion = shot.camera_motion or "static"
    subtitle = shot.dialogue if skipped and (shot.dialogue or "").strip() else None

    clip_version = _next_version(session, story.id, "CLIP", "shot", shot.shot_id)
    clip_path = _media_path(story.id, "clips", shot.shot_id, clip_version, "clip.mp4")
    media.render_clip(
        source_path=source_image,
        source_is_video=False,
        audio_path=audio_local,
        duration=float(duration),
        motion=motion,
        subtitle=subtitle,
        out_path=clip_path,
    )

    try:
        clip_url = upload_file(clip_path).url
    except Exception as exc:  # noqa: BLE001
        log.warning("CLIP 上传 asset-store 失败，保留本地: %s", exc)
        clip_url = None

    clip = _persist_clip(
        session,
        story_id=story.id,
        shot_id=shot.shot_id,
        local_path=clip_path,
        url=clip_url,
        params={
            "duration_sec": round(float(duration), 3),
            "motion": motion,
            "subtitle": subtitle,
            "source": "static_skip_talk" if skipped else "static",
        },
        source_asset_ids=[image.id],
    )
    shot.clip_asset_id = clip.id  # 新成片自动成为当前视频（跳过后静帧兜底同理）
    shot.status = "READY"
    return {"shot_id": shot.shot_id, "status": "READY", "clip": clip_path}


def render_shot(session: Session, shot_pk: int, force: bool = True) -> dict:
    """单镜头补片（人工重出）：force 时不吃旧 CLIP。"""
    shot = session.get(Shot, shot_pk)
    if shot is None:
        raise NotFound(f"镜头不存在: {shot_pk}")
    story = session.get(Story, shot.story_id)
    if story is None:
        raise NotFound(f"故事不存在: {shot.story_id}")
    outcome = _render_one_shot(session, story=story, shot=shot, media=MediaAdapter(), force=force)
    session.commit()
    return outcome


def render_story_clips(session: Session, story_id: int, force: bool = False) -> dict:
    """整阶段逐镜头出片（不拼接）：MATERIALS 阶段只备剪映素材，成片由人工在剪映完成。"""
    story = session.get(Story, story_id)
    if story is None:
        raise NotFound(f"故事不存在: {story_id}")
    media = MediaAdapter()
    summary: dict[str, str] = {}
    ready = 0
    for shot in sorted(story.shots, key=lambda x: x.sequence):
        outcome = _render_one_shot(session, story=story, shot=shot, media=media, force=force)
        summary[shot.shot_id] = outcome["status"]
        ready += 1 if outcome.get("clip") else 0
    session.commit()
    return {"story_id": story_id, "clips": summary, "ready": ready, "total": len(summary)}
