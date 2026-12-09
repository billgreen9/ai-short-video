"""pl_job 串行队列：入队 / 出队 / 收尾。

v5 用这张表取代 Temporal 做调度：机器状态只有 DB 一份，页面直接查队列，
worker 按 group 各起一条线程串行取活（本机模型互斥、内存受限）。
人工点「重新生成」= 插队入队，不受阶段推进约束。
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..common.errors import InvalidOutput, NotFound
from ..common.stages import GROUP_IMAGE
from ..db.models import Job

log = logging.getLogger(__name__)

MANUAL_PRIORITY = 0        # 人工触发的重生成排最前
DEFAULT_PRIORITY = 100
QUEUED = "QUEUED"
RUNNING = "RUNNING"
DONE = "DONE"
FAILED = "FAILED"
CANCELED = "CANCELED"


def enqueue(session: Session, story_id: int, kind: str, *, group: str = GROUP_IMAGE,
            ref_type: str = "", ref_id: str = "", payload: dict[str, Any] | None = None,
            priority: int = DEFAULT_PRIORITY, manual: bool = False) -> Job:
    """幂等入队：同 story+kind+ref 已有排队/在跑任务时提级复用，不重复排队。"""
    prio = MANUAL_PRIORITY if manual else priority
    existing = session.execute(
        select(Job).where(
            Job.story_id == story_id,
            Job.kind == kind,
            Job.ref_type == ref_type,
            Job.ref_id == ref_id,
            Job.status.in_([QUEUED, RUNNING]),
        ).order_by(Job.id.desc())
    ).scalars().first()
    if existing:
        if existing.status == QUEUED and prio < existing.priority:
            existing.priority = prio
            session.commit()
        return existing
    job = Job(story_id=story_id, kind=kind, group=group, ref_type=ref_type,
              ref_id=ref_id, payload=payload or {}, priority=prio, status=QUEUED)
    session.add(job)
    session.commit()
    return job


def claim(session: Session, group: str) -> Job | None:
    """取该组的下一个任务；skip_locked 允许多进程安全并发取活。"""
    job = session.execute(
        select(Job)
        .where(Job.group == group, Job.status == QUEUED)
        .order_by(Job.priority, Job.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    ).scalar_one_or_none()
    if job is None:
        return None
    job.status = RUNNING
    job.attempts = (job.attempts or 0) + 1
    job.started_at = datetime.now()
    job.error = None
    session.commit()
    return job


def finish(session: Session, job: Job, result: dict[str, Any] | None = None) -> None:
    job.status = DONE
    job.result = result or {}
    job.finished_at = datetime.now()
    session.commit()


def fail(session: Session, job: Job, error: str, *, retry: bool = True) -> None:
    job.error = str(error)[:2000]
    if retry and (job.attempts or 0) < (job.max_attempts or 1):
        job.status = QUEUED
        job.started_at = None
        job.priority = max(job.priority, DEFAULT_PRIORITY)   # 自动重试不再插队
    else:
        job.status = FAILED
        job.finished_at = datetime.now()
    session.commit()


def get(session: Session, job_id: int) -> Job:
    job = session.get(Job, job_id)
    if job is None:
        raise NotFound(f"job {job_id} 不存在")
    return job


def story_jobs(session: Session, story_id: int, limit: int = 200) -> list[Job]:
    return list(session.execute(
        select(Job).where(Job.story_id == story_id).order_by(Job.id.desc()).limit(limit)
    ).scalars())


def queue_view(session: Session, groups: tuple[str, ...]) -> dict[str, dict[str, int]]:
    rows = session.execute(
        select(Job.group, Job.status, func.count()).group_by(Job.group, Job.status)
    ).all()
    out: dict[str, dict[str, int]] = {g: {} for g in groups}
    for group, status, count in rows:
        out.setdefault(group, {})[status] = count
    return out


def cancel_story(session: Session, story_id: int) -> int:
    res = session.execute(
        update(Job)
        .where(Job.story_id == story_id, Job.status.in_([QUEUED, RUNNING]))
        .values(status=CANCELED, finished_at=datetime.now())
    )
    session.commit()
    return res.rowcount or 0


def cancel(session: Session, job_id: int) -> Job:
    """取消排队中的任务；条件更新保证不会误取消刚被 worker 领走的任务。"""
    job = get(session, job_id)
    if job.status == CANCELED:
        return job
    res = session.execute(
        update(Job)
        .where(Job.id == job_id, Job.status == QUEUED)
        .values(status=CANCELED, finished_at=datetime.now())
    )
    session.commit()
    session.refresh(job)
    if not res.rowcount:
        raise InvalidOutput(f"任务状态为 {job.status}，只有排队中的任务可以取消")
    return job


def requeue_interrupted(session: Session) -> int:
    """worker 重启收尾：把上次进程留下的 RUNNING 任务重新排队（幂等任务可安全重跑）。"""
    res = session.execute(
        update(Job).where(Job.status == RUNNING).values(status=QUEUED, started_at=None)
    )
    session.commit()
    return res.rowcount or 0
