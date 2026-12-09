"""v5 串行队列 worker：每个 group 一个线程，同组同一时刻只跑一个 job。

分组即本机互斥边界：image 串行跑 flux/qwen-image，video 跑 ffmpeg，text/audio 走云端。
worker 只在阶段内干活，不跨阶段推进——前进由人工 `/advance` 触发（审核不能被自动流水线绕过）。

约定：`pl_job.ref_id` 存对象**数据库主键**（不是 S01 这类业务编号），
`ref_id` 为空表示故事级任务（整阶段批处理）。
"""
from __future__ import annotations

import dataclasses
import logging
import threading
from typing import Any, Callable

from sqlalchemy.orm import Session

from .common import stages
from .common.errors import Cancelled, ConfigError, InvalidOutput, NotFound, ToolNotFound
from .config import settings
from .db.base import SessionLocal
from .db.models import Job, Story
from .domain import (
    asset_service,
    audio_service,
    board_service,
    canvas_service,
    export_service,
    job_service,
    render_service,
    stage_service,
    story_service,
)

log = logging.getLogger(__name__)

# 这些失败重试没有意义：对象缺失 / 输出非法 / 人工取消 / 工具没装
NO_RETRY = (NotFound, InvalidOutput, Cancelled, ToolNotFound, ConfigError)


def _payload(job: Job) -> dict[str, Any]:
    return dict(job.payload or {})


def _pk(job: Job) -> int:
    try:
        return int(job.ref_id)
    except (TypeError, ValueError):
        raise InvalidOutput(f"任务缺少合法对象主键: kind={job.kind} ref_id={job.ref_id!r}") from None


def _as_dict(res: Any) -> dict[str, Any]:
    if isinstance(res, dict):
        return res
    if dataclasses.is_dataclass(res) and not isinstance(res, type):
        return dataclasses.asdict(res)
    dump = getattr(res, "model_dump", None)
    if callable(dump):
        return dict(dump())
    return {"result": str(res)} if res is not None else {}


DISPATCH: dict[str, Callable[[Session, Job], Any]] = {
    "EXPAND": lambda s, j: story_service.expand_story(s, j.story_id),
    "SPLIT": lambda s, j: story_service.split_script(s, j.story_id),
    "CHARACTER": lambda s, j: asset_service.generate_character_assets(s, j.story_id),
    "CHARACTER_ONE": lambda s, j: asset_service.regenerate_character(s, _pk(j), _payload(j).get("note")),
    "SCENE": lambda s, j: asset_service.generate_scene_assets(s, j.story_id),
    "SCENE_ONE": lambda s, j: asset_service.regenerate_scene(s, _pk(j), _payload(j).get("note")),
    "AUDIO": lambda s, j: audio_service.synthesize_story_audio(s, j.story_id),
    "AUDIO_ONE": lambda s, j: audio_service.regenerate_shot_audio(s, _pk(j)),
    "BOARD": lambda s, j: board_service.generate_missing_boards(s, j.story_id),
    "BOARD_ONE": lambda s, j: board_service.generate_board(
        s, _pk(j), _payload(j).get("note"), size=_payload(j).get("size")
    ),
    # 画布阶段已下线，NODE_* 仅保留给历史任务
    "NODE_PROMPT": lambda s, j: canvas_service.generate_missing_prompts(s, j.story_id),
    "NODE_PROMPT_ONE": lambda s, j: canvas_service.regenerate_prompt(s, _pk(j)),
    "NODE_IMAGE": lambda s, j: canvas_service.generate_node_image(
        s, _pk(j),
        note=_payload(j).get("note"),
        allow_missing_refs=bool(_payload(j).get("allow_missing_refs")),
    ),
    "TALK": lambda s, j: canvas_service.submit_talk(s, _pk(j)),
    "CLIP": lambda s, j: (
        render_service.render_shot(s, _pk(j), force=bool(_payload(j).get("force", True)))
        if j.ref_id else render_service.render_story_clips(s, j.story_id)
    ),
    "EXPORT": lambda s, j: export_service.prepare_and_export(s, j.story_id),
}


def execute(session: Session, job: Job) -> None:
    """跑一个已占用的任务：成功记 result，失败按可重试性决定是否回队，最后刷新运行态。"""
    story_id = job.story_id
    handler = DISPATCH.get(job.kind)
    story = session.get(Story, story_id)
    if story is None:
        job_service.fail(session, job, f"故事不存在: {story_id}", retry=False)
        return
    if story.status == stages.STATUS_CANCELED:
        job_service.fail(session, job, "任务已取消", retry=False)
        return
    if handler is None:
        job_service.fail(session, job, f"未知任务类型: {job.kind}", retry=False)
        return

    try:
        result = handler(session, job)
        job_service.finish(session, job, _as_dict(result))
    except NO_RETRY as exc:
        session.rollback()
        job_service.fail(session, job, f"{type(exc).__name__}: {exc}", retry=False)
    except Exception as exc:  # noqa: BLE001  模型/网络类失败交给重试
        log.exception("job %s(%s) 执行失败", job.id, job.kind)
        session.rollback()
        job_service.fail(session, job, f"{type(exc).__name__}: {exc}")
    finally:
        try:
            stage_service.refresh(session, story_id)
        except Exception:  # noqa: BLE001  运行态刷新失败不影响任务结论
            session.rollback()
            log.exception("阶段运行态刷新失败 story=%s", story_id)


def claim_and_run(group: str) -> bool:
    """取该组的一个任务跑完；无活可取返回 False（供线程退避轮询与测试驱动）。"""
    session = SessionLocal()
    try:
        job = job_service.claim(session, group)
    except Exception:  # noqa: BLE001  取活本身失败（库抖动）不应终止线程
        log.exception("claim %s 组任务失败", group)
        session.close()
        return False
    if job is None:
        session.close()
        return False
    try:
        execute(session, job)
    finally:
        session.close()
    return True


class GroupThread(threading.Thread):
    """单组串行消费线程：锁在 DB 侧（skip_locked + 每组一线程），进程内无需再加锁。"""

    def __init__(self, group: str, stop: threading.Event) -> None:
        super().__init__(name=f"pipeline-{group}", daemon=True)
        self.group = group
        self.stop = stop

    def run(self) -> None:
        log.info("worker 线程启动: %s", self.group)
        while not self.stop.is_set():
            if not claim_and_run(self.group):
                self.stop.wait(settings.queue_poll_interval)
        log.info("worker 线程退出: %s", self.group)


def _groups() -> tuple[str, ...]:
    configured = tuple(g.strip() for g in (settings.worker_groups or "").split(",") if g.strip())
    return configured or stages.JOB_GROUPS


def start_worker(groups: tuple[str, ...] | None = None) -> tuple[threading.Thread, ...]:
    """服务启动时调用：先把上次进程留下的 RUNNING 任务回队，再拉起每组线程。"""
    session = SessionLocal()
    try:
        requeued = job_service.requeue_interrupted(session)
    finally:
        session.close()
    target = groups or _groups()
    stop = threading.Event()
    threads = []
    for group in target:
        thread = GroupThread(group, stop)
        thread.start()
        threads.append(thread)
    log.info("v5 worker 启动: groups=%s requeued=%s", ",".join(target), requeued)
    return tuple(threads)


def stop_worker(threads: tuple[threading.Thread, ...] | None = None) -> None:
    for thread in threads or ():
        event = getattr(thread, "stop", None)
        if event is not None:
            event.set()


def pump_once(groups: tuple[str, ...] | None = None) -> int:
    """同步各跑一个任务（测试与命令行手动驱动用，不起线程）。"""
    return sum(1 for group in (groups or _groups()) if claim_and_run(group))


def main() -> None:
    import time

    logging.basicConfig(level=settings.log_level)
    threads = start_worker()
    print(f"[pipeline-worker] groups={[t.group for t in threads]} 运行中，Ctrl-C 退出", flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        stop_worker(threads)


if __name__ == "__main__":
    main()
