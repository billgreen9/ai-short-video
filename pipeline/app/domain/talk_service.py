"""开口说话任务（v5.4）：pipeline 只传原图 + 配音 + 目标尺寸，裁剪/回贴归数字人。

- 提交：POST {dh}/api/talk/submit，payload 带 task_no / image_url / audio_url / spec /
  回调地址与 token；数字人侧自动检测人脸、给出裁剪建议，人工确认后直出。
- 回调：数字人回传**整帧成片**（已把胸像视频贴回原图并混入配音），这里直接落
  `CLIP` 资产，不再做任何裁剪或二次合成。
"""
from __future__ import annotations

import logging
import secrets
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from ..adapters.media import MediaAdapter
from ..adapters.storage import download_url, local_asset_path, upload_file
from ..common.errors import InvalidOutput, NotFound
from ..config import settings
from ..db.models import Asset, CanvasNode, Shot, Story, TalkTask

log = logging.getLogger(__name__)

LIVE_TASK_STATUSES = ("PENDING", "RENDERING")


def _shot(session: Session, shot_id: int) -> Shot:
    shot = session.get(Shot, shot_id)
    if shot is None:
        raise NotFound(f"镜头不存在: {shot_id}")
    return shot


def _abs_media(path: str | None) -> str | None:
    """本地媒体 → 可跨服务访问的绝对 URL（数字人页面走 pipeline 的 /media 静态挂载）。"""
    if not path:
        return None
    try:
        rel = Path(path).relative_to(settings.media_root)
    except ValueError:
        return None
    return f"{settings.pipeline_base_url}/media/{rel.as_posix()}"


def _asset_url(asset: Asset) -> str | None:
    """资产对外地址：云盘 URL 优先，其次本地 /media。"""
    if asset.url:
        return asset.url
    return _abs_media(asset.file_path)


def _speaker_name(story: Story, shot: Shot) -> str:
    return next(
        ((c.name or c.char_id) for c in story.characters if c.char_id == (shot.speaker_id or "")),
        shot.speaker_id or "",
    )


# ---------- 任务号 ----------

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


def latest_for_shot(session: Session, shot: Shot) -> TalkTask | None:
    return (
        session.query(TalkTask)
        .filter(TalkTask.shot_id == shot.id)
        .order_by(TalkTask.id.desc())
        .first()
    )


def current_clip(session: Session, shot: Shot) -> Asset | None:
    """该镜头当前采用的分镜视频：人工指定优先，否则最新 CLIP 版本。"""
    if shot.clip_asset_id:
        asset = session.get(Asset, shot.clip_asset_id)
        if asset is not None and asset.asset_type == "CLIP" and asset.ref_id == shot.shot_id:
            return asset
    return (
        session.query(Asset)
        .filter(
            Asset.story_id == shot.story_id,
            Asset.asset_type == "CLIP",
            Asset.ref_type == "shot",
            Asset.ref_id == shot.shot_id,
        )
        .order_by(Asset.version.desc())
        .first()
    )


# ---------- 提交数字人 ----------

def _submit_to_dh(task: TalkTask, shot: Shot, story: Story | None) -> str | None:
    """推任务到数字人侧（幂等：同 task_no 重复提交由数字人侧复用）。返回错误信息。"""
    import requests

    image_url = task.image_url or _abs_media(task.image_path)
    audio_url = task.audio_url or _abs_media(task.audio_path)
    if not image_url or not audio_url:
        return "缺少图片或配音的可访问地址"
    payload = {
        "task_no": task.task_no,
        "story_id": task.story_id,
        "shot_id": shot.shot_id,
        "sequence": shot.sequence,
        "speaker": _speaker_name(story, shot) if story else "",
        "dialogue": shot.dialogue or "",
        "image_url": image_url,
        "audio_url": audio_url,
        "spec": task.spec or settings.video_target,
        "callback_url": f"{settings.pipeline_base_url}/api/pipeline/talk-callback",
        "token": task.callback_token,
    }
    try:
        resp = requests.post(f"{settings.dh_base_url}/api/talk/submit", json=payload, timeout=60)
    except requests.RequestException as exc:
        return f"数字人服务不可达: {exc}"
    if resp.status_code >= 300:
        return f"数字人受理失败 HTTP {resp.status_code}: {resp.text[:300]}"
    return None


def submit_task(
    session: Session,
    *,
    shot: Shot,
    image_asset: Asset,
    spec: str,
) -> TalkTask:
    """创建/复用该镜头的口型任务并推送数字人（同镜头固定同一任务号，重试幂等）。"""
    story = session.get(Story, shot.story_id)
    image_url = _asset_url(image_asset)
    if not image_url:
        raise InvalidOutput(f"镜头 {shot.shot_id} 的分镜图片没有可访问地址")
    if not (shot.audio_url or "").strip():
        raise InvalidOutput(f"镜头 {shot.shot_id} 还没有配音")

    task = latest_for_shot(session, shot)
    if task is None:
        task = TalkTask(
            story_id=shot.story_id,
            shot_id=shot.id,
            task_no=_next_task_no(session, shot),
            status="PENDING",
            callback_token=secrets.token_urlsafe(24),
        )
        session.add(task)
    task.image_asset_id = image_asset.id
    task.image_path = image_asset.file_path
    task.image_url = image_url
    task.audio_url = shot.audio_url
    task.spec = spec
    task.status = "PENDING"
    task.error = None
    task.video_path = None
    task.video_url = None
    task.finished_at = None
    session.flush()
    shot.talk_task_id = task.id
    session.commit()

    err = _submit_to_dh(task, shot, story)
    if err:
        task.status = "FAILED"
        task.error = err[:500]
        session.commit()
        log.warning("口型任务推送数字人失败 task_no=%s: %s", task.task_no, err)
    return task


# ---------- 状态标记 ----------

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
    _sync_node_status(session, task)
    return task


def skip_task(session: Session, task_no: str, reason: str = "") -> TalkTask:
    """人工决定该镜头不做口型（MATERIALS 用静帧兜底出片）。"""
    task = get_task(session, task_no)
    task.status = "SKIPPED"
    task.error = reason or "人工跳过"
    session.commit()
    return task


def _sync_node_status(session: Session, task: TalkTask) -> None:
    node = (
        session.query(CanvasNode)
        .filter(CanvasNode.story_id == task.story_id,
                CanvasNode.kind == "VIDEO",
                CanvasNode.node_key == f"talk:{task.shot_id}")
        .first()
    )
    if node is None:
        return
    node.status = "READY" if task.status == "DONE" else task.status
    node.error = task.error
    session.flush()


# ---------- 回调收包 ----------

def ingest_callback(
    session: Session,
    task_no: str,
    *,
    token: str | None = None,
    ok: bool = True,
    video_url: str | None = None,
    video_path: str | None = None,
    duration_sec: float | None = None,
    crop_box: dict | None = None,
    viseme_key: str | None = None,
    dh_task_id: str | None = None,
    error: str | None = None,
) -> TalkTask:
    """数字人回传整帧成片 → 直接落 CLIP 资产（不再二次合成）。"""
    task = get_task(session, task_no)
    if task.callback_token and (token or "") != task.callback_token:
        raise InvalidOutput(f"回调 token 不匹配: {task_no}")
    if viseme_key:
        task.viseme_key = viseme_key
    if dh_task_id:
        task.dh_task_id = dh_task_id
    if crop_box:
        task.crop_box = crop_box

    if not ok:
        task.status = "FAILED"
        task.error = (error or "数字人侧生成失败")[:500]
        session.commit()
        _sync_node_status(session, task)
        log.warning("口型任务失败 task_no=%s: %s", task_no, task.error)
        return task

    shot = session.get(Shot, task.shot_id)
    if shot is None:
        raise NotFound(f"任务关联镜头已不存在: {task_no}")
    if not video_url and not (video_path and Path(video_path).exists()):
        raise InvalidOutput("回传缺少 video_url / video_path")

    from .asset_service import _next_version

    version = _next_version(session, task.story_id, "CLIP", "shot", shot.shot_id)
    dest = local_asset_path(task.story_id, "CLIP", shot.shot_id, version, "talk.mp4")
    local = video_path if video_path and Path(video_path).exists() else None
    if local is None:
        try:
            local = download_url(video_url, dest)
        except Exception as exc:  # noqa: BLE001
            raise InvalidOutput(f"数字人成片取回失败：{exc}") from exc
    elif local != dest:
        import shutil

        shutil.copy2(local, dest)
        local = dest

    media = MediaAdapter()
    dur = float(duration_sec or 0.0) or media.probe_duration(dest)
    url: str | None = video_url
    if not url or str(url).startswith("/media/"):
        try:
            url = upload_file(dest).url
        except Exception as exc:  # noqa: BLE001
            log.warning("数字人成片上传 asset-store 失败，保留本地: %s", exc)
            url = _abs_media(dest)

    asset = Asset(
        story_id=task.story_id,
        asset_type="CLIP",
        ref_type="shot",
        ref_id=shot.shot_id,
        version=version,
        file_path=dest,
        url=url,
        model_name="digital-human/composite",
        model_params={
            "duration_sec": round(dur, 3),
            "spec": task.spec,
            "viseme_key": task.viseme_key or "",
            "dh_task_id": task.dh_task_id or "",
            "task_no": task.task_no,
        },
        source_asset_ids=[task.image_asset_id] if task.image_asset_id else [],
        review_status="APPROVED",
    )
    session.add(asset)
    session.flush()

    shot.clip_asset_id = asset.id  # 新成片自动成为该镜头当前视频，旧版本留在历史里
    shot.duration_sec = round(max(float(shot.duration_sec or 0.0), dur), 3)
    task.video_path = dest
    task.video_url = url
    task.duration_sec = round(dur, 3)
    task.status = "DONE"
    task.error = None
    task.finished_at = datetime.now()
    session.commit()
    _sync_node_status(session, task)
    log.info("口型回传完成 task_no=%s asset_id=%s dur=%.2fs", task.task_no, asset.id, dur)
    return task


# ---------- 分镜视频历史 ----------

def list_shot_videos(session: Session, shot_pk: int) -> dict:
    """该镜头全部 CLIP 版本（新→旧）+ 当前采用标记，供历史浮层切换/删除。"""
    shot = _shot(session, shot_pk)
    current = current_clip(session, shot)
    assets = (
        session.query(Asset)
        .filter(
            Asset.story_id == shot.story_id,
            Asset.asset_type == "CLIP",
            Asset.ref_type == "shot",
            Asset.ref_id == shot.shot_id,
        )
        .order_by(Asset.version.desc())
        .all()
    )
    items = []
    for a in assets:
        params = a.model_params or {}
        src_id = next((x for x in (a.source_asset_ids or []) if isinstance(x, int)), None)
        src = session.get(Asset, src_id) if src_id else None
        if src is not None:
            source_label = f"主图 v{src.version}" + ("（当前主图）" if shot.current_asset_id == src.id else "")
        else:
            source_label = ""
        items.append({
            "id": a.id,
            "version": a.version,
            "url": a.url or _abs_media(a.file_path),
            "media_url": _abs_media(a.file_path),
            "duration_sec": params.get("duration_sec"),
            "spec": params.get("spec") or "",
            "task_no": params.get("task_no") or "",
            "source_asset_id": src.id if src is not None else None,
            "source_label": source_label,
            "is_current": bool(current and a.id == current.id),
            "created_at": a.created_at.isoformat() if a.created_at else None,
        })
    return {"shot_id": shot.shot_id, "current": current.id if current else None, "items": items}


def adopt_video(session: Session, shot_pk: int, asset_id: int) -> dict:
    """人工把某个历史版本设为该镜头采用的分镜视频（合成导出按它取片）。"""
    shot = _shot(session, shot_pk)
    asset = session.get(Asset, asset_id)
    if (
        asset is None
        or asset.story_id != shot.story_id
        or asset.asset_type != "CLIP"
        or asset.ref_type != "shot"
        or asset.ref_id != shot.shot_id
    ):
        raise NotFound(f"分镜视频不存在: {asset_id}")
    shot.clip_asset_id = asset.id
    session.commit()
    return {"shot_id": shot.shot_id, "asset_id": asset.id, "version": asset.version}


def delete_videos(session: Session, shot_pk: int, asset_ids: list[int]) -> dict:
    """删除该镜头的历史成片（记录 + 本地文件）；当前采用的版本整体拒删。"""
    from ..db.models import Review

    shot = _shot(session, shot_pk)
    current = current_clip(session, shot)
    assets: list[Asset] = []
    for asset_id in dict.fromkeys(asset_ids):
        asset = session.get(Asset, asset_id)
        if (
            asset is None
            or asset.story_id != shot.story_id
            or asset.asset_type != "CLIP"
            or asset.ref_type != "shot"
            or asset.ref_id != shot.shot_id
        ):
            raise InvalidOutput(f"只能删除本镜头的分镜视频: asset {asset_id}")
        if current is not None and asset.id == current.id:
            raise InvalidOutput(
                f"v{asset.version} 是当前采用的分镜视频，先切换成其他版本再删除"
            )
        assets.append(asset)
    for asset in assets:
        session.query(Review).filter(Review.asset_id == asset.id).delete()
        path = asset.file_path
        session.delete(asset)
        session.flush()
        if path:
            try:
                local = Path(path).resolve()
                local.relative_to(Path(settings.media_root).resolve())
                local.unlink(missing_ok=True)
            except ValueError:
                pass  # 不在本地素材目录内（如云盘地址），只删数据库记录
            except OSError:
                log.warning("删除分镜视频文件失败: %s", path)
    session.commit()
    return {"shot_id": shot.shot_id, "deleted": [a.id for a in assets]}


# ---------- 视图 ----------

def talk_view(session: Session, task: TalkTask) -> dict:
    """数字人任务页 / 画布视频节点共用的任务视图。"""
    shot = session.get(Shot, task.shot_id)
    story = session.get(Story, task.story_id)
    return {
        "task_no": task.task_no,
        "status": task.status,
        "story_id": task.story_id,
        "shot_id": shot.shot_id if shot else task.shot_id,
        "shot_pk": task.shot_id,
        "sequence": shot.sequence if shot else 0,
        "speaker": _speaker_name(story, shot) if story and shot else "",
        "dialogue": (shot.dialogue or "") if shot else "",
        "image": {
            "asset_id": task.image_asset_id,
            "path": task.image_path,
            "url": task.image_url,
            "media_url": _abs_media(task.image_path) or task.image_url,
            "spec": task.spec,
        },
        "audio": {
            "path": task.audio_path,
            "url": task.audio_url,
            "media_url": task.audio_url or _abs_media(task.audio_path),
            "duration_sec": task.duration_sec,
        },
        "crop_box": task.crop_box or {},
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


def list_tasks(session: Session, story_id: int | None = None) -> list[dict]:
    query = session.query(TalkTask)
    if story_id is not None:
        query = query.filter(TalkTask.story_id == story_id)
    tasks = query.order_by(TalkTask.id.asc()).all()
    views = [talk_view(session, task) for task in tasks]
    views.sort(key=lambda v: (v["story_id"], v["sequence"]))
    return views
