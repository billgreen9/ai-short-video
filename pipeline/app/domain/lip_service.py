"""唇同步编排领域服务（Phase 5 + 人工卡点）。

说话镜头链路（严格人工卡点模式，`settings.human_review_gates=True`）：

  融合底图 ──▶ ① rembg 抠图（MATTE，待人工确认）
                ├─ 通过 ──▶ ② 人脸检测（FACEBOX 框线叠加 + FACECROP 裁脸预览，待确认/改框）
                │            ├─ 通过（或人工改框后通过）──▶ ③ 人工点“生成口型视频” ──▶ TALKING
                │            └─ 驳回 ──▶ 重检 / 改框
                └─ 驳回 ──▶ 重抠图

- 每个中间产物先落 `CANDIDATE`，人工 `APPROVED` 后才解锁下一阶段；
- 人脸框支持人工修改（`edit_shot_face_box` 写入确认/改后框，并重出裁脸预览）；
- 关闭 `human_review_gates` 时退回旧的自动一口气跑完链路（中间产物自动通过），便于联调。

降级：
- 抠图失败：不裁人头，bbox 置空整图进唇同步，告警继续；
- 唇同步失败：退化为静态底片视频（标记 fallback），不中断其他镜头；
- 无台词 / 无融合图 / 无配音：跳过或置 PENDING，不硬跑。
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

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


# 卡点阶段状态
WAITING_REVIEW = "WAITING_REVIEW"
GATE_BLOCKED = "GATE_BLOCKED"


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


def _approved_asset(
    session: Session, story_id: int, asset_type: str, ref_id: str
) -> Asset | None:
    """最新一个人工/审核通过的资产；没有则 None。"""
    asset = _latest_asset(session, story_id, asset_type, "shot", ref_id)
    if asset and asset.review_status == "APPROVED":
        return asset
    return None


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
    review_status: str = "APPROVED",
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
        review_status=review_status,
    )
    session.add(asset)
    session.flush()
    return asset


def _resolve_inputs(
    session: Session, story: Story, shot: Shot
) -> tuple[dict[str, Any], Asset, str, str, float] | None:
    """校验台词 / 融合图 / 配音，返回 (outcome, comp, comp_local, audio_local, duration)。"""
    if not (shot.dialogue or "").strip():
        return {"shot_id": shot.shot_id, "status": "SKIPPED", "reason": "no_dialogue"}
    comp = session.get(Asset, shot.current_asset_id) if shot.current_asset_id else None
    if comp is None:
        return {"shot_id": shot.shot_id, "status": "PENDING", "reason": "no_composition"}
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

    duration = shot.duration_sec or (
        (shot.audio_duration_sec or 2.0) + settings.pre_roll + settings.post_roll
    )
    return None, comp, comp_local, audio_local, duration


# ---------- 阶段 ①：rembg 抠图 ----------

def stage_matting(
    session: Session,
    story: Story,
    shot: Shot,
    matting: MattingAdapter,
    force: bool = False,
) -> dict:
    resolved = _resolve_inputs(session, story, shot)
    if resolved is not None and not isinstance(resolved, tuple):
        return resolved  # type: ignore[return-value]
    _, comp, comp_local, _, _ = resolved  # type: ignore[misc]

    if not force:
        if approved := _approved_asset(session, story.id, "MATTE", shot.shot_id):
            return {"shot_id": shot.shot_id, "stage": "matting", "status": "READY", "reason": "reused"}

    bbox: list[int] | None = None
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
            review_status="CANDIDATE",
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("镜头 %s 抠图失败: %s", shot.shot_id, exc)
        shot.status = "FAILED"
        session.commit()
        return {"shot_id": shot.shot_id, "stage": "matting", "status": "FAILED", "reason": f"matting: {exc}"}

    session.commit()
    return {
        "shot_id": shot.shot_id,
        "stage": "matting",
        "status": WAITING_REVIEW,
        "matte_asset_id": matte_asset.id,
        "bbox": bbox,
    }


# ---------- 阶段 ②：人脸检测 + 裁脸预览 ----------

def stage_face_detect(
    session: Session,
    story: Story,
    shot: Shot,
    lipsync: LipSyncAdapter,
    force: bool = False,
) -> dict:
    resolved = _resolve_inputs(session, story, shot)
    if resolved is not None and not isinstance(resolved, tuple):
        return resolved  # type: ignore[return-value]
    _, comp, comp_local, _, _ = resolved  # type: ignore[misc]

    matte = _approved_asset(session, story.id, "MATTE", shot.shot_id)
    if matte is None:
        return {"shot_id": shot.shot_id, "stage": "facebox", "status": GATE_BLOCKED,
                "reason": "matting_not_approved"}

    if not force:
        if approved := _approved_asset(session, story.id, "FACEBOX", shot.shot_id):
            return {"shot_id": shot.shot_id, "stage": "facebox", "status": "READY", "reason": "reused"}

    face_version = _next_version(session, story.id, "FACEBOX", "shot", shot.shot_id)
    overlay_png = _media_path(story.id, "faces", shot.shot_id, face_version, "overlay.png")
    crop_png = _media_path(story.id, "faces", shot.shot_id, face_version, "crop.png")

    try:
        det = lipsync.detect_faces(comp_local, overlay_png, crop_png)
    except Exception as exc:  # noqa: BLE001
        log.warning("镜头 %s 人脸检测失败: %s", shot.shot_id, exc)
        return {"shot_id": shot.shot_id, "stage": "facebox", "status": "FAILED", "reason": f"detect: {exc}"}

    faces = det.get("faces") or []
    bbox = det.get("bbox")
    source_ids = [comp.id, matte.id]

    overlay_url = _safe_upload(overlay_png)
    facebox_asset = _persist_media_asset(
        session,
        story_id=story.id,
        asset_type="FACEBOX",
        ref_id=shot.shot_id,
        local_path=overlay_png,
        url=overlay_url,
        model_name="yunet+dwpose",
        params={"faces": faces, "selected": det.get("selected", 0), "bbox": bbox,
                "edited": False, "width": det.get("width"), "height": det.get("height")},
        source_asset_ids=source_ids,
        review_status="CANDIDATE",
    )

    crop_asset: Asset | None = None
    if bbox and Path(crop_png).exists():
        crop_url = _safe_upload(crop_png)
        crop_asset = _persist_media_asset(
            session,
            story_id=story.id,
            asset_type="FACECROP",
            ref_id=shot.shot_id,
            local_path=crop_png,
            url=crop_url,
            model_name="dwpose",
            params={"bbox": bbox},
            source_asset_ids=[facebox_asset.id],
            review_status="CANDIDATE",
        )

    session.commit()
    return {
        "shot_id": shot.shot_id,
        "stage": "facebox",
        "status": WAITING_REVIEW,
        "facebox_asset_id": facebox_asset.id,
        "facecrop_asset_id": crop_asset.id if crop_asset else None,
        "bbox": bbox,
        "faces": faces,
    }


def _refresh_crop(
    session: Session,
    story: Story,
    shot: Shot,
    facebox: Asset,
    bbox: list[int],
    model_name: str,
    edited: bool,
) -> None:
    """按指定框重出 FACECROP 预览（在 conda 子进程内裁脸），落新版本 CANDIDATE。"""
    comp = session.get(Asset, shot.current_asset_id) if shot.current_asset_id else None
    comp_local = _ensure_local(session, comp) if comp else None
    if not comp_local:
        return
    crop_png = _media_path(
        story.id, "faces", shot.shot_id,
        _next_version(session, story.id, "FACECROP", "shot", shot.shot_id), "crop.png",
    )
    LipSyncAdapter().crop_face(comp_local, crop_png, bbox)
    _persist_media_asset(
        session,
        story_id=story.id,
        asset_type="FACECROP",
        ref_id=shot.shot_id,
        local_path=crop_png,
        url=_safe_upload(crop_png),
        model_name=model_name,
        params={"bbox": bbox, "edited": edited},
        source_asset_ids=[facebox.id],
        review_status="CANDIDATE",
    )


def edit_shot_face_box(session: Session, shot_id: int, bbox: list[int]) -> dict:
    """人工修改人脸框：写回 FACEBOX 确认框，并重出 FACECROP 预览（重新挂起待审）。"""
    shot = session.get(Shot, shot_id)
    if shot is None:
        raise NotFound(f"镜头不存在: {shot_id}")
    story = session.get(Story, shot.story_id)
    if story is None:
        raise NotFound(f"故事不存在: {shot.story_id}")

    facebox = _latest_asset(session, story.id, "FACEBOX", "shot", shot.shot_id)
    if facebox is None:
        return {"shot_id": shot.shot_id, "status": GATE_BLOCKED, "reason": "no_facebox"}

    if not (isinstance(bbox, list) and len(bbox) == 4):
        raise NotFound("人脸框必须为 [x1,y1,x2,y2]")
    x1, y1, x2, y2 = [int(round(v)) for v in bbox]
    if x2 <= x1 or y2 <= y1:
        raise NotFound("人脸框坐标非法")
    box = [x1, y1, x2, y2]

    _refresh_crop(session, story, shot, facebox, box, "manual", True)
    params = dict(facebox.model_params or {})
    params.update({"bbox": box, "edited": True})
    facebox.model_params = params
    facebox.review_status = "CANDIDATE"
    session.commit()
    return {"shot_id": shot.shot_id, "status": WAITING_REVIEW, "bbox": box}


def select_shot_face(session: Session, shot_id: int, index: int) -> dict:
    """从检测候选脸中重选一张：切 selected 索引，按该脸框重出裁脸预览（重新挂起待审）。"""
    shot = session.get(Shot, shot_id)
    if shot is None:
        raise NotFound(f"镜头不存在: {shot_id}")
    story = session.get(Story, shot.story_id)
    if story is None:
        raise NotFound(f"故事不存在: {shot.story_id}")

    facebox = _latest_asset(session, story.id, "FACEBOX", "shot", shot.shot_id)
    if facebox is None:
        return {"shot_id": shot.shot_id, "status": GATE_BLOCKED, "reason": "no_facebox"}

    params = dict(facebox.model_params or {})
    faces = params.get("faces") or []
    if not isinstance(index, int) or not (0 <= index < len(faces)):
        raise NotFound(f"候选脸索引非法: {index}")
    box = [int(v) for v in faces[index]["bbox"]]

    _refresh_crop(session, story, shot, facebox, box, "yunet", False)
    params.update({"selected": index, "bbox": box, "edited": False})
    facebox.model_params = params
    facebox.review_status = "CANDIDATE"
    session.commit()
    return {"shot_id": shot.shot_id, "status": WAITING_REVIEW, "selected": index, "bbox": box}


# ---------- 阶段 ③：唇同步（人工触发） ----------

def stage_lipsync(
    session: Session,
    story: Story,
    shot: Shot,
    media: MediaAdapter,
    lipsync: LipSyncAdapter,
    force: bool = False,
) -> dict:
    resolved = _resolve_inputs(session, story, shot)
    if resolved is not None and not isinstance(resolved, tuple):
        return resolved  # type: ignore[return-value]
    _, comp, comp_local, audio_local, duration = resolved  # type: ignore[misc]

    matte = _approved_asset(session, story.id, "MATTE", shot.shot_id)
    facebox = _approved_asset(session, story.id, "FACEBOX", shot.shot_id)
    facecrop = _approved_asset(session, story.id, "FACECROP", shot.shot_id)
    missing = [name for name, a in
               (("matting", matte), ("facebox", facebox), ("facecrop", facecrop)) if a is None]
    if missing:
        return {"shot_id": shot.shot_id, "stage": "lipsync", "status": GATE_BLOCKED,
                "reason": f"not_approved: {','.join(missing)}"}

    if not force:
        if approved := _approved_asset(session, story.id, "TALKING", shot.shot_id):
            return {"shot_id": shot.shot_id, "stage": "lipsync", "status": "READY", "reason": "reused"}

    # 人工确认 / 改后的紧人脸框；检测失败（无框）时交 runner 内部 DWPose 逐帧检测。
    face_bbox = (facebox.model_params or {}).get("bbox")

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
            res = lipsync.lipsync(base_mp4, audio_local, talking_mp4, bbox=face_bbox)
            log.info("镜头 %s 唇同步完成 %s", shot.shot_id, res.output)
        except Exception as exc:  # noqa: BLE001
            log.warning("镜头 %s 唇同步失败，降级静态底片: %s", shot.shot_id, exc)
            talking_mp4 = base_mp4
            fallback = True
            lip_error = str(exc)[:300]
            talk_model = "static-fallback"

    talk_url = _safe_upload(talking_mp4)
    source_ids = [comp.id]
    if matte is not None:
        source_ids.append(matte.id)
    if facebox is not None:
        source_ids.append(facebox.id)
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
            "bbox": face_bbox,
            "duration_sec": round(duration, 3),
            "audio_url": shot.audio_url,
            "error": lip_error,
        },
        source_asset_ids=source_ids,
        review_status="APPROVED",
    )

    shot.status = "READY"
    session.commit()
    return {
        "shot_id": shot.shot_id,
        "stage": "lipsync",
        "status": "READY" if not fallback else "READY_FALLBACK",
        "fallback": fallback,
        "bbox": face_bbox,
        "duration_sec": round(duration, 3),
    }


# ---------- 旧版自动一口气跑完（gates 关闭时联调用） ----------

def _legacy_one_shot(
    session: Session,
    story: Story,
    shot: Shot,
    matting: MattingAdapter,
    media: MediaAdapter,
    lipsync: LipSyncAdapter,
    force: bool = False,
) -> dict:
    resolved = _resolve_inputs(session, story, shot)
    if resolved is not None and not isinstance(resolved, tuple):
        return resolved  # type: ignore[return-value]
    _, comp, comp_local, audio_local, duration = resolved  # type: ignore[misc]

    if not force:
        if approved := _approved_asset(session, story.id, "TALKING", shot.shot_id):
            return {"shot_id": shot.shot_id, "status": "READY", "reason": "reused"}

    bbox: list[int] | None = None
    matte_asset: Asset | None = None
    matte_version = _next_version(session, story.id, "MATTE", "shot", shot.shot_id)
    person_png = _media_path(story.id, "matting", shot.shot_id, matte_version, "person.png")
    mask_png = _media_path(story.id, "matting", shot.shot_id, matte_version, "mask.png")
    try:
        m = matting.matting(comp_local, person_png, mask_png)
        bbox = m.bbox
        matte_asset = _persist_media_asset(
            session, story_id=story.id, asset_type="MATTE", ref_id=shot.shot_id,
            local_path=person_png, url=_safe_upload(person_png), model_name=settings.rembg_model,
            params={"bbox": bbox, "width": m.width, "height": m.height, "mask": mask_png},
            source_asset_ids=[comp.id],
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("镜头 %s 抠图失败，整图进唇同步: %s", shot.shot_id, exc)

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
            face_bbox = bbox if settings.lipsync_use_person_bbox else None
            res = lipsync.lipsync(base_mp4, audio_local, talking_mp4, bbox=face_bbox)
            log.info("镜头 %s 唇同步完成 %s", shot.shot_id, res.output)
        except Exception as exc:  # noqa: BLE001
            log.warning("镜头 %s 唇同步失败，降级静态底片: %s", shot.shot_id, exc)
            talking_mp4 = base_mp4
            fallback = True
            lip_error = str(exc)[:300]
            talk_model = "static-fallback"

    source_ids = [comp.id]
    if matte_asset is not None:
        source_ids.append(matte_asset.id)
    _persist_media_asset(
        session, story_id=story.id, asset_type="TALKING", ref_id=shot.shot_id,
        local_path=talking_mp4, url=_safe_upload(talking_mp4), model_name=talk_model,
        params={"fallback": fallback, "bbox": bbox, "duration_sec": round(duration, 3),
                "audio_url": shot.audio_url, "error": lip_error},
        source_asset_ids=source_ids,
    )
    shot.status = "READY"
    session.commit()
    return {"shot_id": shot.shot_id, "status": "READY" if not fallback else "READY_FALLBACK",
            "fallback": fallback, "bbox": bbox, "duration_sec": round(duration, 3)}


# ---------- 批量 / 手动入口 ----------

def generate_shot_lipsync(session: Session, story_id: int) -> dict:
    story = session.get(Story, story_id)
    if story is None:
        raise NotFound(f"故事不存在: {story_id}")
    matting = MattingAdapter()
    media = MediaAdapter()
    lipsync = LipSyncAdapter()
    summary: dict[str, str] = {}

    for shot in sorted(story.shots, key=lambda x: x.sequence):
        if settings.human_review_gates:
            r1 = stage_matting(session, story, shot, matting)
            summary[shot.shot_id] = r1["status"]
            if r1["status"] == WAITING_REVIEW:
                r2 = stage_face_detect(session, story, shot, lipsync)
                summary[shot.shot_id] = r2["status"]
        else:
            r = _legacy_one_shot(session, story, shot, matting, media, lipsync)
            summary[shot.shot_id] = r["status"]

    story.status = "LIPSYNC_READY" if not settings.human_review_gates else "AWAITING_REVIEW"
    session.commit()
    return summary


def regenerate_shot_lipsync(session: Session, shot_id: int) -> dict:
    shot = session.get(Shot, shot_id)
    if shot is None:
        raise NotFound(f"镜头不存在: {shot_id}")
    story = session.get(Story, shot.story_id)
    if story is None:
        raise NotFound(f"故事不存在: {story.story_id}")

    if settings.human_review_gates:
        matting = MattingAdapter()
        r1 = stage_matting(session, story, shot, matting, force=True)
        if r1["status"] != WAITING_REVIEW:
            return r1
        return stage_face_detect(session, story, shot, LipSyncAdapter(), force=True)

    return _legacy_one_shot(
        session, story, shot, MattingAdapter(), MediaAdapter(), LipSyncAdapter(), force=True,
    )


def run_shot_matting(session: Session, shot_id: int) -> dict:
    shot = session.get(Shot, shot_id)
    if shot is None:
        raise NotFound(f"镜头不存在: {shot_id}")
    story = session.get(Story, shot.story_id)
    return stage_matting(session, story, shot, MattingAdapter())


def run_shot_face_detect(session: Session, shot_id: int) -> dict:
    shot = session.get(Shot, shot_id)
    if shot is None:
        raise NotFound(f"镜头不存在: {shot_id}")
    story = session.get(Story, shot.story_id)
    return stage_face_detect(session, story, shot, LipSyncAdapter())


def run_shot_lipsync(session: Session, shot_id: int) -> dict:
    # 人工在页面点“生成口型视频”即显式触发：重跑唇同步（不命中旧 TALKING 复用），
    # 用上一步人工确认 / 改后的人脸框。
    shot = session.get(Shot, shot_id)
    if shot is None:
        raise NotFound(f"镜头不存在: {shot_id}")
    story = session.get(Story, shot.story_id)
    return stage_lipsync(session, story, shot, MediaAdapter(), LipSyncAdapter(), force=True)


# ---------- 小工具 ----------

def _safe_upload(path: str) -> str | None:
    try:
        return upload_file(path).url
    except Exception as exc:  # noqa: BLE001
        log.warning("资产上传 asset-store 失败，保留本地: %s", exc)
        return None


