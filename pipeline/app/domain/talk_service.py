"""动漫开口说话（手工交接）：融合图裁胸像 → 数字人任务包 → 回调收包。

pipeline 不启数字人的模型进程（本机模型互斥由人工把握）：
出包后在 /api/pipeline/talk-tasks/{task_no} 暴露素材，用户在数字人工作台
录入 5 口型图生成视频，再带一次性 token 回调 /api/pipeline/talk-callback。
"""
from __future__ import annotations

import logging
import secrets
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from ..adapters.media import MediaAdapter
from ..adapters.storage import download_url, local_asset_path, upload_file
from ..common.errors import InvalidOutput, NotFound
from ..config import parse_size, settings
from ..db.models import Asset, Shot, Story, TalkTask
from .asset_service import _ensure_local, _next_version
from .render_service import _latest_asset

log = logging.getLogger(__name__)

LIVE_TASK_STATUSES = ("PENDING", "CLAIMED", "RENDERING")


def _shot(session: Session, shot_id: int) -> Shot:
    shot = session.get(Shot, shot_id)
    if shot is None:
        raise NotFound(f"镜头不存在: {shot_id}")
    return shot


def _story(session: Session, story_id: int) -> Story:
    story = session.get(Story, story_id)
    if story is None:
        raise NotFound(f"故事不存在: {story_id}")
    return story


def _abs_media(path: str | None) -> str | None:
    """本地媒体 → 可跨服务访问的绝对 URL（数字人页面走 pipeline 的 /media 静态挂载）。"""
    if not path:
        return None
    try:
        rel = Path(path).relative_to(settings.media_root)
    except ValueError:
        return None
    return f"{settings.pipeline_base_url}/media/{rel.as_posix()}"


def _clamp_box(box: dict[str, Any], canvas: tuple[int, int]) -> dict[str, int]:
    """把框压回画布内（8 对齐由裁剪侧保证，这里只做边界与正向性）。"""
    fw, fh = canvas
    w = max(8, min(int(box.get("w") or 0), fw))
    h = max(8, min(int(box.get("h") or 0), fh))
    x = max(0, min(int(box.get("x") or 0), fw - w))
    y = max(0, min(int(box.get("y") or 0), fh - h))
    return {"x": x, "y": y, "w": w, "h": h}


def default_bust_box(canvas: tuple[int, int]) -> dict[str, int]:
    """自动胸像框：按 bust_size 居中偏上（头肩通常在画面上 1/3，人工再拖）。"""
    fw, fh = canvas
    bw, bh = parse_size(settings.bust_size)
    w, h = min(bw, fw), min(bh, fh)
    return _clamp_box({"x": (fw - w) // 2, "y": int((fh - h) * 0.25), "w": w, "h": h}, canvas)


def comp_asset(session: Session, shot: Shot) -> Asset | None:
    """镜头可用的融合图：current_asset_id 优先，其次最新一张。"""
    if shot.current_asset_id:
        asset = session.get(Asset, shot.current_asset_id)
        if asset is not None and asset.asset_type == "COMPOSITION":
            return asset
    return _latest_asset(session, shot.story_id, "COMPOSITION", "shot", shot.shot_id)


# ---------- 框录入 ----------

def _positive(box: dict[str, Any]) -> bool:
    """有实际面积才算圈了框；空框用来表示「取消圈定」，不能夹成 8×8。"""
    return int(box.get("w") or 0) > 0 and int(box.get("h") or 0) > 0


def set_boxes(
    session: Session,
    shot_id: int,
    *,
    bust_box: dict | None = None,
    head_box: dict | None = None,
    mouth_box: dict | None = None,
) -> Shot:
    """人工圈定写回：bust_box 为融合图像素，head/mouth_box 为胸像像素。"""
    shot = _shot(session, shot_id)
    canvas = parse_size(settings.comp_size)
    if bust_box is not None:
        shot.bust_box = _clamp_box(bust_box, canvas) if _positive(bust_box) else {}
    if head_box is not None:
        bs = parse_size(settings.bust_size)
        shot.head_box = _clamp_box(head_box, bs) if _positive(head_box) else {}
    if mouth_box is not None:
        bs = parse_size(settings.bust_size)
        shot.mouth_box = _clamp_box(mouth_box, bs) if _positive(mouth_box) else {}
    session.commit()
    return shot


# ---------- 胸像裁剪 ----------

def _matching_bust(session: Session, shot: Shot, comp_id: int, box: dict) -> Asset | None:
    last = _latest_asset(session, shot.story_id, "BUST", "shot", shot.shot_id)
    if last is None:
        return None
    params = last.model_params or {}
    same = params.get("box") == box and params.get("source_asset_id") == comp_id
    if same and (last.file_path or last.url):
        return last
    return None


def build_bust(session: Session, shot_id: int, *, force: bool = False) -> dict:
    """按 bust_box 从融合图裁出胸像，落 BUST 资产（只裁不放大，尺寸即说话视频尺寸）。"""
    shot = _shot(session, shot_id)
    story = _story(session, shot.story_id)
    comp = comp_asset(session, shot)
    if comp is None:
        raise InvalidOutput(f"镜头 {shot.shot_id} 还没有融合图，先在「融合图确认」生成并通过")
    source = _ensure_local(session, comp)
    if not source:
        raise InvalidOutput(f"镜头 {shot.shot_id} 的融合图文件不可用")

    canvas = parse_size(settings.comp_size)
    box = _clamp_box(shot.bust_box or default_bust_box(canvas), canvas)
    if not shot.bust_box:
        shot.bust_box = box

    if not force:
        cached = _matching_bust(session, shot, comp.id, box)
        if cached is not None:
            return _bust_view(cached, box, canvas)

    version = _next_version(session, story.id, "BUST", "shot", shot.shot_id)
    out_path = local_asset_path(story.id, "BUST", shot.shot_id, version, "bust.png")
    MediaAdapter().crop_image(source, out_path, (box["x"], box["y"], box["w"], box["h"]))

    url: str | None = None
    try:
        url = upload_file(out_path).url
    except Exception as exc:  # noqa: BLE001  上传失败不阻断本地留档
        log.warning("胸像上传 asset-store 失败，保留本地文件: %s", exc)

    asset = Asset(
        story_id=story.id,
        asset_type="BUST",
        ref_type="shot",
        ref_id=shot.shot_id,
        version=version,
        file_path=out_path,
        url=url,
        model_name="ffmpeg-crop",
        model_params={"box": box, "canvas": f"{canvas[0]}x{canvas[1]}", "source_asset_id": comp.id},
        source_asset_ids=[comp.id],
        review_status="APPROVED",
    )
    session.add(asset)
    session.flush()
    return _bust_view(asset, box, canvas)


def _bust_view(asset: Asset, box: dict, canvas: tuple[int, int]) -> dict:
    return {
        "asset_id": asset.id,
        "url": asset.url or _abs_media(asset.file_path),
        "path": asset.file_path,
        "size": f"{box['w']}x{box['h']}",
        "box": box,
        "canvas": f"{canvas[0]}x{canvas[1]}",
        "version": asset.version,
    }


# ---------- 配音素材 ----------

def _voice_wav(session: Session, shot: Shot) -> tuple[str | None, float]:
    """镜头配音 → 16k 单声道 WAV（数字人唇驱动输入），已转好则直接复用。"""
    if not shot.audio_url:
        return None, 0.0
    dest = local_asset_path(shot.story_id, "AUDIO", shot.shot_id, 1, "voice16k.wav")
    media = MediaAdapter()
    if not Path(dest).exists():
        # download_url 对 /media/ 前缀直接回本地路径，故以其返回值为准，不能假设落到 raw 文件名
        raw = download_url(shot.audio_url, str(Path(dest).with_name("voice.raw")))
        media.to_wav(raw, dest)
    return dest, media.probe_duration(dest)


# ---------- 任务包 ----------

def _next_task_no(session: Session, shot: Shot) -> str:
    base = f"T{shot.story_id:03d}{shot.id:05d}"
    taken = {
        no
        for (no,) in session.query(TalkTask.task_no).filter(TalkTask.task_no.like(f"{base}%")).all()
    }
    if base not in taken:
        return base
    n = 2
    while f"{base}-{n}" in taken:
        n += 1
    return f"{base}-{n}"


def get_task(session: Session, task_no: str) -> TalkTask:
    task = session.query(TalkTask).filter(TalkTask.task_no == task_no).first()
    if task is None:
        raise NotFound(f"口型任务不存在: {task_no}")
    return task


def open_task(session: Session, shot_id: int) -> dict:
    """出包（幂等）：同镜头还有未完成任务就复用任务号，只刷新素材与框。"""
    shot = _shot(session, shot_id)
    if not (shot.dialogue or "").strip():
        raise InvalidOutput(f"镜头 {shot.shot_id} 没有台词，无需口型视频")

    bust = build_bust(session, shot.id)
    wav, wav_dur = _voice_wav(session, shot)
    if wav is None:
        raise InvalidOutput(f"镜头 {shot.shot_id} 还没有配音，先在「口型视频确认」生成 TTS")

    task = (
        session.query(TalkTask)
        .filter(TalkTask.shot_id == shot.id, TalkTask.status.in_(LIVE_TASK_STATUSES))
        .order_by(TalkTask.id.desc())
        .first()
    )
    if task is None:
        task = TalkTask(
            story_id=shot.story_id,
            shot_id=shot.id,
            task_no=_next_task_no(session, shot),
            status="PENDING",
            callback_token=secrets.token_urlsafe(24),
        )
        session.add(task)
    task.bust_asset_id = bust["asset_id"]
    task.bust_path = bust["path"]
    task.bust_url = bust["url"]
    task.bust_size = bust["size"]
    task.audio_path = wav
    task.audio_url = _abs_media(wav)
    task.duration_sec = round(wav_dur, 3) or task.duration_sec
    task.head_box = shot.head_box or {}
    task.mouth_box = shot.mouth_box or {}
    task.error = None
    session.flush()
    shot.talk_task_id = task.id
    session.commit()
    return talk_view(session, task)


def mark_rendering(session: Session, task_no: str, *, dh_task_id: str | None = None, viseme_key: str | None = None) -> TalkTask:
    """数字人页面开始渲染时占用任务（仅状态跟踪，不承担跨服务锁）。"""
    task = get_task(session, task_no)
    task.status = "RENDERING"
    task.claimed_at = task.claimed_at or datetime.now()
    if dh_task_id:
        task.dh_task_id = dh_task_id
    if viseme_key:
        task.viseme_key = viseme_key
    session.commit()
    return task


def skip_task(session: Session, task_no: str, reason: str = "") -> TalkTask:
    """人工决定该镜头不做口型（直接用静态融合图 + 运镜出片）。"""
    task = get_task(session, task_no)
    task.status = "SKIPPED"
    task.error = reason or "人工跳过"
    session.commit()
    return task


def ingest_callback(
    session: Session,
    task_no: str,
    *,
    token: str | None = None,
    ok: bool = True,
    video_url: str | None = None,
    video_path: str | None = None,
    duration_sec: float | None = None,
    viseme_key: str | None = None,
    dh_task_id: str | None = None,
    error: str | None = None,
) -> TalkTask:
    """收包：把数字人回传的口型视频落 TALKING 资产，供 CLIP 回贴。"""
    task = get_task(session, task_no)
    if task.callback_token and (token or "") != task.callback_token:
        raise InvalidOutput(f"回调 token 不匹配: {task_no}")
    if viseme_key:
        task.viseme_key = viseme_key
    if dh_task_id:
        task.dh_task_id = dh_task_id

    if not ok:
        task.status = "FAILED"
        task.error = (error or "数字人侧生成失败")[:500]
        session.commit()
        log.warning("口型任务失败 task_no=%s: %s", task_no, task.error)
        return task

    shot = session.get(Shot, task.shot_id)
    if shot is None:
        raise NotFound(f"任务关联镜头已不存在: {task_no}")

    local = video_path if video_path and Path(video_path).exists() else None
    version = _next_version(session, task.story_id, "TALKING", "shot", shot.shot_id)
    dest = local_asset_path(task.story_id, "TALKING", shot.shot_id, version, "talk.mp4")
    if local is None:
        if not video_url:
            raise InvalidOutput("回传缺少 video_url / video_path")
        try:
            local = download_url(video_url, dest)
        except Exception as exc:  # noqa: BLE001
            raise InvalidOutput(f"口型视频取回失败：{exc}") from exc
    elif local != dest:
        # 复制而非搬走：数字人侧的任务目录要留档，回传原文件不能消失
        shutil.copy2(local, dest)
        local = dest

    media = MediaAdapter()
    dur = float(duration_sec or 0.0) or media.probe_duration(dest)
    url: str | None = video_url
    if not url or url.startswith("/media/"):
        try:
            url = upload_file(dest).url
        except Exception as exc:  # noqa: BLE001
            log.warning("口型视频上传 asset-store 失败，保留本地: %s", exc)
            url = _abs_media(dest)

    asset = Asset(
        story_id=task.story_id,
        asset_type="TALKING",
        ref_type="shot",
        ref_id=shot.shot_id,
        version=version,
        file_path=dest,
        url=url,
        model_name="digital-human/viseme",
        model_params={
            "duration_sec": round(dur, 3),
            "bust_size": task.bust_size,
            "viseme_key": task.viseme_key or "",
            "dh_task_id": task.dh_task_id or "",
            "task_no": task.task_no,
        },
        source_asset_ids=[task.bust_asset_id] if task.bust_asset_id else [],
        review_status="APPROVED",
    )
    session.add(asset)
    session.flush()

    # 时长以实测口型视频为准，CLIP 阶段据此对齐音频与画面
    shot.duration_sec = round(max(float(shot.duration_sec or 0.0), dur + settings.pre_roll + settings.post_roll), 3)
    task.video_path = dest
    task.video_url = url
    task.duration_sec = round(dur, 3)
    task.status = "DONE"
    task.error = None
    task.finished_at = datetime.now()
    session.commit()
    log.info("口型回传完成 task_no=%s asset_id=%s dur=%.2fs", task.task_no, asset.id, dur)
    return task


def talk_view(session: Session, task: TalkTask) -> dict:
    """数字人任务页 / 工作台共用的任务包视图。"""
    shot = session.get(Shot, task.shot_id)
    story = session.get(Story, task.story_id)
    speaker = ""
    if shot and story:
        speaker = next(
            ((c.name or c.char_id) for c in story.characters if c.char_id == (shot.speaker_id or "")),
            shot.speaker_id or "",
        )
    bust_box = dict(shot.bust_box or {}) if shot else {}
    return {
        "task_no": task.task_no,
        "status": task.status,
        "story_id": task.story_id,
        "shot_id": shot.shot_id if shot else task.shot_id,
        "shot_pk": task.shot_id,
        "sequence": shot.sequence if shot else 0,
        "speaker": speaker,
        "dialogue": (shot.dialogue or "") if shot else "",
        "bust": {
            "path": task.bust_path,
            "url": task.bust_url,
            "media_url": _abs_media(task.bust_path) or task.bust_url,
            "size": task.bust_size,
            "box": bust_box,
            "canvas": settings.comp_size,
        },
        "audio": {
            "path": task.audio_path,
            "url": task.audio_url or _abs_media(task.audio_path),
            "media_url": _abs_media(task.audio_path) or task.audio_url,
            "duration_sec": task.duration_sec,
        },
        "head_box": task.head_box or {},
        "mouth_box": task.mouth_box or {},
        "video": {"path": task.video_path, "url": task.video_url, "duration_sec": task.duration_sec},
        "viseme_key": task.viseme_key or "",
        "dh_task_id": task.dh_task_id or "",
        "callback_url": f"{settings.pipeline_base_url}/api/pipeline/talk-callback",
        "token": task.callback_token,
        "workbench_url": f"{settings.dh_base_url}/anime-talk?task_no={task.task_no}",
        "error": task.error,
        "created_at": task.created_at.isoformat() if task.created_at else None,
        "updated_at": task.updated_at.isoformat() if task.updated_at else None,
    }


def talking_asset(session: Session, shot: Shot) -> Asset | None:
    """镜头最新一张口型视频资产（CLIP 回贴与闸门判定共用）。"""
    return _latest_asset(session, shot.story_id, "TALKING", "shot", shot.shot_id)


def list_tasks(session: Session, story_id: int | None = None) -> list[dict]:
    query = session.query(TalkTask)
    if story_id is not None:
        query = query.filter(TalkTask.story_id == story_id)
    tasks = query.order_by(TalkTask.id.asc()).all()
    views = [talk_view(session, task) for task in tasks]
    views.sort(key=lambda v: (v["story_id"], v["sequence"]))
    return views
