"""阶段闸门服务：就绪判定 + 人工推进 + 阶段任务入队。

v5 里只有这里会写 `Story.stage`，而且只由人工点「确认推进」触发；
worker 只跑阶段内的生成任务，绝不跨阶段自动推进。
"""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..common.errors import InvalidOutput, NotFound
from ..common.stages import (
    GROUP_AUDIO,
    GROUP_IMAGE,
    GROUP_TEXT,
    GROUP_VIDEO,
    STATUS_CANCELED,
    STATUS_FAILED,
    STATUS_READY,
    STATUS_RUNNING,
    STATUS_WAITING,
    TERMINAL_STATUSES,
    next_stage,
    prev_stage,
)
from ..db.models import Asset, Shot, Story
from . import job_service
from .job_service import Job

log = logging.getLogger(__name__)

APPROVED = "APPROVED"


def get_story(session: Session, story_id: int) -> Story:
    story = session.get(Story, story_id)
    if story is None:
        raise NotFound(f"故事不存在: {story_id}")
    return story


def speaking_shots(story: Story) -> list[Shot]:
    """有台词的镜头才需要口型视频。"""
    return [s for s in sorted(story.shots, key=lambda x: x.sequence) if (s.dialogue or "").strip()]


def _asset_of(session: Session, asset_id: int | None) -> Asset | None:
    return session.get(Asset, asset_id) if asset_id else None


def _latest_shot_asset(session: Session, shot: Shot, asset_type: str) -> Asset | None:
    """镜头最新一版指定类型资产（资产按业务编号 shot_id 归档，与 asset_service 一致）。"""
    return session.execute(
        select(Asset)
        .where(
            Asset.story_id == shot.story_id,
            Asset.asset_type == asset_type,
            Asset.ref_type == "shot",
            Asset.ref_id == shot.shot_id,
        )
        .order_by(Asset.version.desc())
        .limit(1)
    ).scalars().first()


def gate(session: Session, story: Story) -> dict[str, Any]:
    """当前阶段的放行条件：blockers 为空才允许推进。"""
    stage = story.stage
    blockers: list[str] = []
    detail: dict[str, Any] = {}

    if stage == "DRAFT":
        if not story.raw_text.strip():
            blockers.append("还没有录入故事原文")
        if not story.shots:
            blockers.append("尚未拆分镜，先跑「扩写 + 拆分镜」")

    elif stage == "SCRIPT":
        shots = sorted(story.shots, key=lambda x: x.sequence)
        detail = {"characters": len(story.characters), "scenes": len(story.scenes), "shots": len(shots)}
        if not shots:
            blockers.append("分镜为空")
        multi = [f"#{s.sequence}" for s in shots if len([c for c in (s.characters or []) if c]) > 1]
        if multi:
            blockers.append("有人物同框的镜头（要求一图一人）：" + "、".join(multi))
        orphan = [f"#{s.sequence}" for s in shots if s.scene_id and
                  s.scene_id not in {x.scene_id for x in story.scenes}]
        if orphan:
            blockers.append("镜头引用了不存在的场景：" + "、".join(orphan))

    elif stage == "ASSETS":
        pending = [c.name or c.char_id for c in story.characters if not _approved_current(session, c)]
        pending += [s.name or s.scene_id for s in story.scenes if not _approved_current(session, s)]
        if pending:
            blockers.append("以下角色/场景图还未通过审核：" + "、".join(pending))

    elif stage == "COMPOSITION":
        pending = [f"#{s.sequence}" for s in sorted(story.shots, key=lambda x: x.sequence)
                   if not _approved_current(session, s, asset_type="COMPOSITION")]
        if pending:
            blockers.append("以下镜头融合图未通过：" + "、".join(pending))

    elif stage == "TALKING":
        pending = []
        for s in sorted(speaking_shots(story), key=lambda x: x.sequence):
            talk = _current_talking(session, s)
            if talk is None and not (s.bust_box or {}).get("w"):
                pending.append(f"#{s.sequence} 未圈定胸像")
            elif not (talk and talk.review_status == APPROVED):
                pending.append(f"#{s.sequence} 说话视频未就绪/未通过")
        if pending:
            blockers.append("；".join(pending))

    elif stage == "MATERIALS":
        missing = [f"#{s.sequence}" for s in sorted(story.shots, key=lambda x: x.sequence)
                   if not _current_clip(session, s)]
        if missing:
            blockers.append("以下镜头还没有成片文件：" + "、".join(missing))

    return {"stage": stage, "ok": not blockers, "blockers": blockers, "detail": detail}


def _approved_current(session: Session, obj: Any, asset_type: str | None = None) -> bool:
    asset = _asset_of(session, getattr(obj, "current_asset_id", None))
    return bool(asset and asset.review_status == APPROVED and
                (asset_type is None or asset.asset_type == asset_type))


def _current_talking(session: Session, shot: Shot) -> Asset | None:
    return _latest_shot_asset(session, shot, "TALKING")


def _current_clip(session: Session, shot: Shot) -> Asset | None:
    return _latest_shot_asset(session, shot, "CLIP")


def enqueue_stage_work(session: Session, story: Story, stage: str, *, force: bool = False) -> list[int]:
    """按阶段把工作丢进队列。

    幂等有两层：队列里已有的排队任务不重复入队；`force=False` 时**已有产物的阶段不再重跑**——
    扩写会覆盖剧本、拆分镜会删掉全部角色/场景/镜头行（`_persist_split`），人工订正和已裁的
    胸像框会一起没了，所以「确认推进」绝不能顺手重跑 ①②。显式重跑只走 `start()`。
    """
    jobs: list[Job] = []
    if stage == "SCRIPT":
        has_script = story.script is not None and bool((story.script.content or "").strip())
        has_shots = bool(session.query(Shot.id).filter(Shot.story_id == story.id).first())
        if force or not has_script:
            jobs.append(job_service.enqueue(session, story.id, "EXPAND", group=GROUP_TEXT))
        if force or not has_shots:
            jobs.append(job_service.enqueue(session, story.id, "SPLIT", group=GROUP_TEXT))
    elif stage == "ASSETS":
        jobs.append(job_service.enqueue(session, story.id, "CHARACTER", group=GROUP_IMAGE))
        jobs.append(job_service.enqueue(session, story.id, "SCENE", group=GROUP_IMAGE))
    elif stage == "COMPOSITION":
        jobs.append(job_service.enqueue(session, story.id, "COMPOSITION", group=GROUP_IMAGE))
    elif stage == "TALKING":
        jobs.append(job_service.enqueue(session, story.id, "AUDIO", group=GROUP_AUDIO))
        for shot in speaking_shots(story):
            if not (shot.bust_box or {}).get("w"):
                jobs.append(job_service.enqueue(
                    session, story.id, "BUST", group=GROUP_VIDEO,
                    ref_type="shot", ref_id=str(shot.id)))
    elif stage == "MATERIALS":
        jobs.append(job_service.enqueue(session, story.id, "CLIP", group=GROUP_VIDEO))
    elif stage == "DONE":
        jobs.append(job_service.enqueue(session, story.id, "EXPORT", group=GROUP_VIDEO))
    return [j.id for j in jobs]


def start(session: Session, story: Story) -> dict[str, Any]:
    """录入原文后「开始任务」／②「重跑扩写+拆分」：显式重跑，会覆盖剧本与拆分结果。"""
    if not story.raw_text.strip():
        raise InvalidOutput("故事原文为空")
    story.status = STATUS_RUNNING
    session.commit()
    ids = enqueue_stage_work(session, story, "SCRIPT", force=True)
    return {"story_id": story.id, "jobs": ids}


def advance(session: Session, story_id: int, *, force: bool = False) -> dict[str, Any]:
    story = get_story(session, story_id)
    if story.status in TERMINAL_STATUSES and story.status != STATUS_FAILED:
        raise InvalidOutput(f"任务已处于 {story.status}，不能推进")
    info = gate(session, story)
    if not info["ok"] and not force:
        raise InvalidOutput("；".join(info["blockers"]))
    target = next_stage(story.stage or "DRAFT")
    if target is None:
        raise InvalidOutput("已经是最后阶段")
    story.stage = target
    story.status = STATUS_RUNNING
    session.commit()
    ids = enqueue_stage_work(session, story, target)
    return {"story_id": story.id, "stage": target, "jobs": ids}


def regress(session: Session, story_id: int) -> dict[str, Any]:
    """回退到上一阶段重做（资产保留，已通过的图不会被删）。"""
    story = get_story(session, story_id)
    target = prev_stage(story.stage or "DRAFT")
    if target is None:
        raise InvalidOutput("已经在第一个阶段")
    story.stage = target
    session.commit()
    refresh(session, story.id)
    return {"story_id": story.id, "stage": target}


def refresh(session: Session, story_id: int) -> dict[str, Any]:
    """刷新运行态：队列里还有活 → RUNNING；闸门过了 → READY；否则等人工。"""
    story = get_story(session, story_id)
    if story.status in (STATUS_CANCELED,):
        return {"status": story.status, "stage": story.stage}
    active = job_service.story_jobs(session, story_id)
    if any(j.status in (job_service.QUEUED, job_service.RUNNING) for j in active):
        story.status = STATUS_RUNNING
    elif story.status not in TERMINAL_STATUSES:
        info = gate(session, story)
        story.status = STATUS_READY if info["ok"] else STATUS_WAITING
    session.commit()
    return {"status": story.status, "stage": story.stage}


def cancel(session: Session, story_id: int) -> dict[str, Any]:
    story = get_story(session, story_id)
    n = job_service.cancel_story(session, story_id)
    story.status = STATUS_CANCELED
    session.commit()
    return {"story_id": story_id, "canceled_jobs": n}
