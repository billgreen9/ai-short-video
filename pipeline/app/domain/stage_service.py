"""阶段闸门服务：就绪判定 + 人工推进 + 阶段任务入队。

v5 里只有这里会写 `Story.stage`，而且只由人工点「确认推进」触发；
worker 只跑阶段内的生成任务，绝不跨阶段自动推进。

阶段：DRAFT → SCRIPT → ROLES → SCENES → BOARDS → DONE
（v5.7 起「素材交付」并入分镜生成：主图/提示词/配音/说话视频人工逐个确认，合成导出在 BOARDS 顶栏）
"""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..common.errors import InvalidOutput, NotFound
from ..common.stages import (
    GROUP_IMAGE,
    GROUP_TEXT,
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
            blockers.append("还没有镜头，先等拆分镜跑完")
        multi = [f"#{s.sequence}" for s in shots if len([c for c in (s.characters or []) if c]) > 1]
        if multi:
            blockers.append("有人物同框的镜头（要求一图一人）：" + "、".join(multi))
        orphan = [f"#{s.sequence}" for s in shots if s.scene_id and
                  s.scene_id not in {x.scene_id for x in story.scenes}]
        if orphan:
            blockers.append("镜头引用了不存在的场景：" + "、".join(orphan))

    elif stage == "ROLES":
        pending = [c.name or c.char_id for c in story.characters if not _approved_current(session, c, "CHARACTER")]
        detail = {"characters": len(story.characters), "approved": len(story.characters) - len(pending)}
        if not story.characters:
            blockers.append("还没有角色，回上一阶段等拆分镜跑完")
        elif pending:
            blockers.append("以下角色定妆图还未确认：" + "、".join(pending))

    elif stage == "SCENES":
        pending = [s.name or s.scene_id for s in story.scenes if not _approved_current(session, s, "SCENE")]
        detail = {"scenes": len(story.scenes), "approved": len(story.scenes) - len(pending)}
        if not story.scenes:
            blockers.append("还没有场景，回上一阶段等拆分镜跑完")
        elif pending:
            blockers.append("以下场景空镜图还未确认：" + "、".join(pending))

    elif stage == "BOARDS":
        shots = sorted(story.shots, key=lambda x: x.sequence)
        active = [s for s in shots if not s.abandoned]
        no_main = [f"#{s.sequence}" for s in active if not s.current_asset_id]
        detail = {
            "shots": len(shots),
            "active": len(active),
            "main": len(active) - len(no_main),
            "abandoned": len(shots) - len(active),
        }
        if no_main:
            blockers.append("以下镜头还没有主图：" + "、".join(no_main))
        talk_pending = [f"#{s.sequence}" for s in speaking_shots(story)
                        if not s.abandoned and _latest_shot_asset(session, s, "CLIP") is None]
        if talk_pending:
            blockers.append("以下说话镜头还没有镜头成片（未跳过说话视频时合成会中止；可点「跳过视频」用静帧兜底）：" + "、".join(talk_pending))

    return {"stage": stage, "ok": not blockers, "blockers": blockers, "detail": detail}


def _approved_current(session: Session, obj: Any, asset_type: str | None = None) -> bool:
    asset = _asset_of(session, getattr(obj, "current_asset_id", None))
    return bool(asset and asset.review_status == APPROVED and
                (asset_type is None or asset.asset_type == asset_type))


def enqueue_stage_work(session: Session, story: Story, stage: str, *, force: bool = False) -> list[int]:
    """按阶段把工作丢进队列（幂等：排队中的同类任务不重复入队）。"""
    jobs: list[Job] = []
    if stage == "SCRIPT":
        has_script = story.script is not None and bool((story.script.content or "").strip())
        has_split = has_script and bool(
            session.query(Shot.id).filter(Shot.story_id == story.id).first()
        )
        if force or not has_script:
            jobs.append(job_service.enqueue(session, story.id, "EXPAND", group=GROUP_TEXT))
        if force or not has_split:
            jobs.append(job_service.enqueue(session, story.id, "SPLIT", group=GROUP_TEXT))
    elif stage == "ROLES":
        jobs.append(job_service.enqueue(session, story.id, "CHARACTER", group=GROUP_IMAGE))
    elif stage == "SCENES":
        jobs.append(job_service.enqueue(session, story.id, "SCENE", group=GROUP_IMAGE))
    # BOARDS / DONE 不自动排队：图、提示词、配音、说话视频全部由人工在页面逐个触发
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
