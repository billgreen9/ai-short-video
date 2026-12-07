"""最终渲染领域服务（Phase 7）。

链路（逐镜头 → 成片）：
- 选源：说话镜头优先用 TALKING 人头视频；否则用融合底图出静态底片；
- CLIP：标准化尺寸/帧率 + 运镜 + 台词字幕烧录 + 台词音频混流（空台词补静音）+ 时长对齐，落 `CLIP` 资产；
- 拼接：按 sequence concat 全部 CLIP，导出 `FINAL` MP4，上传 asset-store，回写 `story.final_video_url` 与 `COMPLETED`。

降级 / 复用：
- 非 force 时已有 APPROVED 的 CLIP / FINAL 直接复用，不重复烧 ffmpeg；
- 镜头缺源（无 TALKING 也无融合图）记 `PENDING` 并跳过，不中断其他镜头；
- BGM / 多图 xfade 本期预留配置，默认关闭。
"""
from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy.orm import Session

from ..adapters.media import MediaAdapter
from ..adapters.storage import download_url, upload_file
from ..common.errors import ModelError, NotFound
from ..config import parse_size, settings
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


def _local_or_download(session: Session, asset: Asset) -> str | None:
    """优先本地 file_path；仅远端 url 时下载到本地中转（保留后缀）。"""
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
    # 断点复用：已有通过审核的 CLIP 直接跳过。
    if not force:
        existing = _latest_asset(session, story.id, "CLIP", "shot", shot.shot_id)
        if existing and existing.review_status == "APPROVED":
            local = _local_or_download(session, existing)
            if local:
                return {"shot_id": shot.shot_id, "status": "READY", "reason": "reused", "clip": local}

    talking = _latest_asset(session, story.id, "TALKING", "shot", shot.shot_id)
    comp = session.get(Asset, shot.current_asset_id) if shot.current_asset_id else None
    if comp is None or comp.asset_type != "COMPOSITION":
        comp = _latest_asset(session, story.id, "COMPOSITION", "shot", shot.shot_id)

    source_video: str | None = None
    source_image: str | None = None
    source_ids: list[int] = []

    if talking is not None:
        source_video = _local_or_download(session, talking)
        source_ids.append(talking.id)
    if comp is not None:
        source_image = _ensure_local(session, comp)
        if source_image:
            source_ids.append(comp.id)
    if source_video is None and source_image is None:
        return {"shot_id": shot.shot_id, "status": "PENDING", "reason": "no_source"}

    # 台词音频（复用本地已下载的 wav）。
    audio_local: str | None = None
    if shot.audio_url:
        audio_local = _media_path(story.id, "audio", shot.shot_id, 1, "voice.wav")
        if not Path(audio_local).exists():
            try:
                audio_local = download_url(shot.audio_url, audio_local)
            except Exception as exc:  # noqa: BLE001
                log.warning("镜头 %s 配音下载失败，按静音处理: %s", shot.shot_id, exc)
                audio_local = None

    duration = shot.duration_sec or shot.audio_duration_sec or settings.silent_shot_duration
    if talking is not None:
        # 口型视频可能比预估时长长，取两者较大值保证嘴型跑完
        duration = max(float(duration), float((talking.model_params or {}).get("duration_sec") or 0.0))
    motion = shot.camera_motion or "static"
    subtitle = shot.dialogue if (shot.dialogue or "").strip() else None

    clip_version = _next_version(session, story.id, "CLIP", "shot", shot.shot_id)
    clip_path = _media_path(story.id, "clips", shot.shot_id, clip_version, "clip.mp4")

    box = shot.bust_box or {}
    overlay = (
        source_video is not None
        and source_image is not None
        and int(box.get("w") or 0) > 0
        and int(box.get("h") or 0) > 0
    )
    if overlay:
        # 说话区只占画面一块：胸像视频回贴到融合底图，人物身形/背景保持审核过的定稿
        media.render_composite_clip(
            base_image_path=source_image,
            overlay_video_path=source_video,
            box=(int(box["x"]), int(box["y"]), int(box["w"]), int(box["h"])),
            canvas=parse_size(settings.comp_size),
            audio_path=audio_local,
            duration=float(duration),
            subtitle=subtitle,
            out_path=clip_path,
        )
    else:
        media.render_clip(
            source_path=source_video or source_image or "",
            source_is_video=source_video is not None,
            audio_path=audio_local,
            duration=float(duration),
            motion=motion,
            subtitle=subtitle,
            out_path=clip_path,
        )

    try:
        uploaded = upload_file(clip_path)
        clip_url = uploaded.url
    except Exception as exc:  # noqa: BLE001  上传失败保留本地留档
        log.warning("CLIP 上传 asset-store 失败，保留本地: %s", exc)
        clip_url = None

    _persist_clip(
        session,
        story_id=story.id,
        shot_id=shot.shot_id,
        local_path=clip_path,
        url=clip_url,
        params={
            "duration_sec": round(float(duration), 3),
            "motion": motion,
            "subtitle": subtitle,
            "source": "composite" if overlay else ("talking" if source_video else "composition"),
            "bust_box": dict(box) if overlay else {},
        },
        source_asset_ids=source_ids,
    )
    shot.status = "READY"
    return {"shot_id": shot.shot_id, "status": "READY", "clip": clip_path}


def render_shot(session: Session, shot_id: int, force: bool = True) -> dict:
    """单镜头成片（人工「重做这个镜头」入口，只烧这一个 ffmpeg）。"""
    shot = session.get(Shot, shot_id)
    if shot is None:
        raise NotFound(f"镜头不存在: {shot_id}")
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


def render_story(session: Session, story_id: int, force: bool = False) -> dict:
    story = session.get(Story, story_id)
    if story is None:
        raise NotFound(f"故事不存在: {story_id}")

    # 断点复用：已有成片且非强制，直接返回。
    if not force:
        final_existing = _latest_asset(session, story.id, "FINAL", "story", str(story.id))
        if final_existing and final_existing.review_status == "APPROVED" and final_existing.url:
            return {
                "story_id": story.id,
                "status": "COMPLETED",
                "reason": "reused",
                "final_url": final_existing.url,
            }

    media = MediaAdapter()
    summary: dict[str, str] = {}
    clip_paths: list[str] = []

    for shot in sorted(story.shots, key=lambda x: x.sequence):
        outcome = _render_one_shot(session, story=story, shot=shot, media=media, force=force)
        summary[shot.shot_id] = outcome["status"]
        if outcome.get("clip"):
            clip_paths.append(outcome["clip"])

    if not clip_paths:
        raise ModelError("没有可渲染的镜头 CLIP，成片导出中止")

    final_version = _next_version(session, story.id, "FINAL", "story", str(story.id))
    final_path = _media_path(story.id, "final", str(story.id), final_version, "final.mp4")
    media.concat_clips(clip_paths, final_path)

    try:
        uploaded = upload_file(final_path)
        final_url = uploaded.url
    except Exception as exc:  # noqa: BLE001
        log.warning("成片上传 asset-store 失败，保留本地: %s", exc)
        final_url = None

    final_asset = Asset(
        story_id=story.id,
        asset_type="FINAL",
        ref_type="story",
        ref_id=str(story.id),
        version=final_version,
        file_path=final_path,
        url=final_url,
        model_name="ffmpeg",
        model_params={"clips": len(clip_paths), "duration_sec": media.probe_duration(final_path)},
        source_asset_ids=[],
        review_status="APPROVED",
    )
    session.add(final_asset)

    story.final_video_url = final_url
    story.status = "COMPLETED"
    story.error = None
    session.commit()

    return {
        "story_id": story.id,
        "status": "COMPLETED",
        "final_url": final_url,
        "clips": summary,
        "duration_sec": final_asset.model_params.get("duration_sec"),
    }
