"""唇同步编排领域服务（Phase 5）。

链路（每个说话镜头）：融合底图 → rembg 抠图（人物 RGBA + mask + bbox）→
静态底片视频（ffmpeg）→ MuseTalk-MLX 唇同步 → 落 MATTE / TALKING 资产。

降级：
- 抠图失败：不裁人头，bbox 置空整图进唇同步，告警继续；
- 唇同步失败：退化为静态底片视频（标记 fallback），不中断其他镜头；
- 无台词 / 无融合图 / 无配音：跳过或置 PENDING，不硬跑。
"""
from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy.orm import Session

from ..adapters.lipsync import LipSyncAdapter
from ..adapters.matting import MattingAdapter
from ..adapters.media import MediaAdapter
from ..adapters.storage import download_url, upload_file
from ..common.errors import NotFound
from ..config import settings
from ..db.models import Asset, Shot, Story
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


def _persist_media_asset(
    session: Session,
    *,
    story_id: int,
    asset_type: str,
    ref_id: str,
    local_path: str,
    url: str | None,
    model_name: str,
    params: dict,
    source_asset_ids: list[int] | None = None,
) -> Asset:
    version = _next_version(session, story_id, asset_type, "shot", ref_id)
    asset = Asset(
        story_id=story_id,
        asset_type=asset_type,
        ref_type="shot",
        ref_id=ref_id,
        version=version,
        file_path=local_path,
        url=url,
        model_name=model_name,
        model_params=params,
        source_asset_ids=source_asset_ids or [],
        review_status="APPROVED",
    )
    session.add(asset)
    session.flush()
    return asset


def _process_shot(
    session: Session,
    *,
    story: Story,
    shot: Shot,
    matting: MattingAdapter,
    media: MediaAdapter,
    lipsync: LipSyncAdapter,
    force: bool = False,
) -> dict:
    if not (shot.dialogue or "").strip():
        return {"shot_id": shot.shot_id, "status": "SKIPPED", "reason": "no_dialogue"}

    comp = session.get(Asset, shot.current_asset_id) if shot.current_asset_id else None
    if comp is None:
        return {"shot_id": shot.shot_id, "status": "PENDING", "reason": "no_composition"}

    # 断点恢复：已有口型视频且就绪，非强制时复用，不重复跑重模型。
    if not force:
        existing = _latest_asset(session, story.id, "TALKING", "shot", shot.shot_id)
        if existing and existing.review_status == "APPROVED":
            return {"shot_id": shot.shot_id, "status": "READY", "reason": "reused"}
    comp_local = _ensure_local(session, comp)
    if not comp_local:
        return {"shot_id": shot.shot_id, "status": "PENDING", "reason": "composition_unreachable"}

    if not shot.audio_url:
        shot.status = "FAILED"
        session.commit()
        return {"shot_id": shot.shot_id, "status": "FAILED", "reason": "no_audio"}

    audio_local = _media_path(story.id, "audio", shot.shot_id, 1, "voice.wav")
    try:
        audio_local = download_url(shot.audio_url, audio_local)
    except Exception as exc:  # noqa: BLE001
        shot.status = "FAILED"
        session.commit()
        return {"shot_id": shot.shot_id, "status": "FAILED", "reason": f"audio_download: {exc}"}

    duration = shot.duration_sec or ((shot.audio_duration_sec or 2.0) + settings.pre_roll + settings.post_roll)

    # ---- 抠图（light 组）；失败降级为整图入唇同步 ----
    bbox: list[int] | None = None
    matte_asset: Asset | None = None
    matte_version = _next_version(session, story.id, "MATTE", "shot", shot.shot_id)
    person_png = _media_path(story.id, "matting", shot.shot_id, matte_version, "person.png")
    mask_png = _media_path(story.id, "matting", shot.shot_id, matte_version, "mask.png")
    try:
        m = matting.matting(comp_local, person_png, mask_png)
        bbox = m.bbox
        uploaded = upload_file(person_png)
        matte_asset = _persist_media_asset(
            session,
            story_id=story.id,
            asset_type="MATTE",
            ref_id=shot.shot_id,
            local_path=person_png,
            url=uploaded.url,
            model_name=settings.rembg_model,
            params={"bbox": bbox, "width": m.width, "height": m.height, "mask": mask_png},
            source_asset_ids=[comp.id],
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("镜头 %s 抠图失败，整图进唇同步: %s", shot.shot_id, exc)

    # ---- 静态底片视频 ----
    talk_version = _next_version(session, story.id, "TALKING", "shot", shot.shot_id)
    base_mp4 = _media_path(story.id, "talking", shot.shot_id, talk_version, "base.mp4")
    media.build_static_video(comp_local, base_mp4, duration)

    talking_mp4 = _media_path(story.id, "talking", shot.shot_id, talk_version, "talking.mp4")
    fallback = False
    lip_error: str | None = None
    talk_model = "musetalk-mlx"

    if not settings.lip_sync_enabled:
        talking_mp4 = base_mp4
        fallback = True
        lip_error = "lip_sync_disabled"
    else:
        try:
            # rembg 的 bbox 是整个人物级包围盒，不是紧人脸框；默认不交回 runner，
            # 由 DWPose 关键点逐帧检测紧人脸裁切框（见 config.lipsync_use_person_bbox）。
            face_bbox = bbox if settings.lipsync_use_person_bbox else None
            res = lipsync.lipsync(base_mp4, audio_local, talking_mp4, bbox=face_bbox)
            log.info("镜头 %s 唇同步完成 %s", shot.shot_id, res.output)
        except Exception as exc:  # noqa: BLE001  降级静态底片
            log.warning("镜头 %s 唇同步失败，降级静态底片: %s", shot.shot_id, exc)
            talking_mp4 = base_mp4
            fallback = True
            lip_error = str(exc)[:300]
            talk_model = "static-fallback"

    try:
        uploaded = upload_file(talking_mp4)
        talk_url = uploaded.url
    except Exception as exc:  # noqa: BLE001  上传失败保留本地留档
        log.warning("人头视频上传 asset-store 失败，保留本地: %s", exc)
        talk_url = None

    source_ids = [comp.id]
    if matte_asset is not None:
        source_ids.append(matte_asset.id)
    _persist_media_asset(
        session,
        story_id=story.id,
        asset_type="TALKING",
        ref_id=shot.shot_id,
        local_path=talking_mp4,
        url=talk_url,
        model_name=talk_model,
        params={
            "fallback": fallback,
            "bbox": bbox,
            "duration_sec": round(duration, 3),
            "audio_url": shot.audio_url,
            "error": lip_error,
        },
        source_asset_ids=source_ids,
    )

    shot.status = "READY"
    session.commit()
    return {
        "shot_id": shot.shot_id,
        "status": "READY" if not fallback else "READY_FALLBACK",
        "fallback": fallback,
        "bbox": bbox,
        "duration_sec": round(duration, 3),
    }


def generate_shot_lipsync(session: Session, story_id: int) -> dict:
    story = session.get(Story, story_id)
    if story is None:
        raise NotFound(f"故事不存在: {story_id}")
    matting = MattingAdapter()
    media = MediaAdapter()
    lipsync = LipSyncAdapter()
    summary: dict[str, str] = {}

    for shot in sorted(story.shots, key=lambda x: x.sequence):
        outcome = _process_shot(
            session, story=story, shot=shot, matting=matting, media=media, lipsync=lipsync,
            force=False,
        )
        summary[shot.shot_id] = outcome["status"]

    story.status = "LIPSYNC_READY"
    session.commit()
    return summary


def regenerate_shot_lipsync(session: Session, shot_id: int) -> dict:
    shot = session.get(Shot, shot_id)
    if shot is None:
        raise NotFound(f"镜头不存在: {shot_id}")
    story = session.get(Story, shot.story_id)
    if story is None:
        raise NotFound(f"故事不存在: {shot.story_id}")
    outcome = _process_shot(
        session,
        story=story,
        shot=shot,
        matting=MattingAdapter(),
        media=MediaAdapter(),
        lipsync=LipSyncAdapter(),
        force=True,
    )
    return outcome
