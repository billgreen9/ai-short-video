"""节点执行 worker：独立进程运行，主服务重启不打断在跑任务"""
import logging
import os
import signal
import time
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from psycopg.types.json import Jsonb

from .. import config, db
from ..services import queue
from ..services.executor import (
    MINIMAX_ENGINE,
    complete_minimax_run,
    execute_run,
    is_minimax_run,
    query_minimax_run,
    submit_minimax_run,
)
from ..services.providers import ProviderError
from ..services.providers.video_minimax import task_error
from ..services.runs import (
    claim_run,
    due_provider_runs,
    fail_stale_runs,
    finish_run,
    get_run,
    mark_provider_submitted,
    pending_runs,
    update_provider_task,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [worker] %(levelname)s %(message)s",
)
log = logging.getLogger("worker")

_running = True
_executor: ThreadPoolExecutor | None = None
_futures: set[Future] = set()


def _stop(signum, frame):  # noqa: ARG001
    global _running
    _running = False
    log.info("收到停止信号，等待当前任务结束")


def _dependencies_state(run: dict) -> tuple[str, str]:
    """返回 (ready|wait|failed, 说明)"""
    for dep in (run.get("depends_on") or {}).values():
        if dep.get("type") != "run":
            continue
        upstream = get_run(int(dep["run_id"]))
        if upstream is None:
            return "failed", f"上游任务 {dep['run_id']} 不存在"
        if upstream["status"] in ("failed", "canceled"):
            return "failed", f"上游任务 {dep['run_id']} {upstream['status']}"
        if upstream["status"] != "succeeded":
            return "wait", ""
    return "ready", ""


def _concurrency_group(run: dict) -> str:
    """本地模型共用一个槽位；外部供应商每家一个并发；ffmpeg 独立。"""
    node_type = run.get("node_type")
    params = run.get("params") or {}
    if node_type == "image_gen":
        model = str(params.get("model") or "flux")
        if model == MINIMAX_ENGINE:
            return "minimax"
        if model == "volcano":
            return "volcano"
        return "local_image"
    if node_type == "video_gen":
        engine = str(params.get("engine") or "ffmpeg")
        if engine == MINIMAX_ENGINE:
            return "minimax"
        if engine == "volcano":
            return "volcano"
        if engine == "flux":
            # 视频 flux 引擎同样占用本机 FLUX 模型
            return "local_image"
        return "ffmpeg"
    if node_type == "timeline":
        return "ffmpeg"
    return "default"


def _minimax_inflight(run_id: int) -> bool:
    """MiniMax 同一时刻只允许一个远端任务在飞（提交后需等轮询完成）。"""
    row = db.fetch_one(
        """
        SELECT 1 AS busy FROM sv_node_run
        WHERE status = 'running' AND node_type = 'video_gen'
          AND params->>'engine' = %s AND id <> %s
        LIMIT 1
        """,
        (MINIMAX_ENGINE, run_id),
    )
    return row is not None


def _elapsed_ms(run: dict) -> int | None:
    started_at = run.get("started_at")
    if started_at is None:
        return None
    return max(0, int((datetime.now(timezone.utc) - started_at).total_seconds() * 1000))


def _next_poll() -> datetime:
    return datetime.now(timezone.utc) + timedelta(seconds=config.MINIMAX_VIDEO_POLL_SECONDS)


def _poll_minimax(run: dict) -> None:
    run_id = run["id"]
    elapsed = _elapsed_ms(run)
    if elapsed is not None and elapsed >= config.MINIMAX_VIDEO_TIMEOUT * 1000:
        message = f"MiniMax H3 生成超时（{config.MINIMAX_VIDEO_TIMEOUT}s），任务 {run['provider_task_id']}"
        finish_run(run_id, "failed", error=message, elapsed_ms=elapsed)
        log.warning("run %s %s", run_id, message)
        return

    try:
        task = query_minimax_run(run)
        status = str(task.get("status") or "")
        if status in {"queued", "running"}:
            update_provider_task(run_id, status, task, _next_poll())
            log.info("run %s MiniMax 任务 %s: %s", run_id, run["provider_task_id"], status)
            return
        if status in {"failed", "cancelled", "canceled"}:
            update_provider_task(run_id, status, task, None)
            message = task_error(task)[:2000]
            finish_run(run_id, "failed", error=message, elapsed_ms=_elapsed_ms(run))
            log.warning("run %s %s", run_id, message)
            return
        if status != "succeeded":
            raise ProviderError(f"MiniMax H3 返回未知任务状态: {status}")

        # 先持久化成功响应，再下载；若下载阶段进程退出，重启后可从 content.url 恢复。
        update_provider_task(run_id, status, task, datetime.now(timezone.utc))
        output, provider = complete_minimax_run(run, task)
    except Exception as exc:  # noqa: BLE001
        message = str(exc)[:2000]
        finish_run(run_id, "failed", error=message, elapsed_ms=_elapsed_ms(run))
        log.warning("run %s MiniMax 任务失败: %s", run_id, message)
        return

    elapsed = _elapsed_ms(run)
    db.execute(
        """
        UPDATE sv_node_run
        SET status = 'succeeded', output = %s, provider = %s, provider_status = 'succeeded',
            error = NULL, elapsed_ms = %s, next_poll_at = NULL,
            finished_at = now(), updated_at = now()
        WHERE id = %s AND status = 'running'
        """,
        (Jsonb(output), provider, elapsed, run_id),
    )
    log.info("run %s MiniMax 任务完成 -> %s", run_id, output.get("url"))


def _handle(run: dict) -> None:
    state, reason = _dependencies_state(run)
    if state == "wait":
        return
    if state == "failed":
        finish_run(run["id"], "failed", error=reason)
        log.info("run %s 上游失败，标记失败: %s", run["id"], reason)
        return

    group = _concurrency_group(run)
    if group == "minimax" and _minimax_inflight(run["id"]):
        return  # 上一单 MiniMax 仍在执行，等它结束再提交
    if not queue.try_acquire(group):
        return

    claimed = claim_run(run["id"])
    if claimed is None:
        queue.release(group)
        return
    assert _executor is not None
    _futures.add(_executor.submit(_execute_claimed, claimed, group, time.time()))


def _execute_claimed(claimed: dict, group: str, started: float) -> None:
    try:
        if is_minimax_run(claimed):
            try:
                task_id = submit_minimax_run(claimed)
            except Exception as exc:  # noqa: BLE001
                elapsed = int((time.time() - started) * 1000)
                message = str(exc)[:2000]
                finish_run(claimed["id"], "failed", error=message, elapsed_ms=elapsed)
                log.warning("run %s MiniMax 提交失败: %s", claimed["id"], message)
                return
            mark_provider_submitted(claimed["id"], task_id, _next_poll())
            log.info("run %s 已提交 MiniMax H3，远端任务 %s", claimed["id"], task_id)
            return
        try:
            output, provider = execute_run(claimed)
        except Exception as exc:  # noqa: BLE001
            elapsed = int((time.time() - started) * 1000)
            message = str(exc)[:2000]
            finish_run(claimed["id"], "failed", error=message, elapsed_ms=elapsed)
            log.warning("run %s 失败 (%.1fs): %s", claimed["id"], elapsed / 1000, message)
            return

        elapsed = int((time.time() - started) * 1000)
        db.execute(
            """
            UPDATE sv_node_run
            SET status = 'succeeded', output = %s, provider = %s, error = NULL,
                elapsed_ms = %s, finished_at = now(), updated_at = now()
            WHERE id = %s AND status = 'running'
            """,
            (Jsonb(output), provider, elapsed, claimed["id"]),
        )
        log.info("run %s 完成 (%.1fs) -> %s", claimed["id"], elapsed / 1000, output.get("url"))
    finally:
        queue.release(group)


def _reap_futures() -> None:
    for future in [item for item in _futures if item.done()]:
        _futures.discard(future)
        exc = future.exception()
        if exc is not None:
            log.warning("执行线程异常: %s", exc)


def main() -> None:
    global _executor
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    db.init_pool()
    queue.reset_all()
    _executor = ThreadPoolExecutor(
        max_workers=config.WORKER_MAX_WORKERS, thread_name_prefix="run"
    )
    pid_file = os.path.join(config.PROJECT_ROOT, ".worker.pid")
    with open(pid_file, "w", encoding="utf-8") as fh:
        fh.write(str(os.getpid()))
    log.info("worker 启动 (PID %s)，轮询间隔 %.1fs", os.getpid(), config.WORKER_POLL_SECONDS)

    try:
        while _running:
            try:
                fail_stale_runs(config.RUN_STALE_SECONDS)
                for run in due_provider_runs(config.WORKER_BATCH):
                    if not _running:
                        break
                    _poll_minimax(run)
                for run in pending_runs(config.WORKER_BATCH):
                    if not _running:
                        break
                    _handle(run)
                _reap_futures()
            except Exception as exc:  # noqa: BLE001
                log.exception("worker 轮询异常: %s", exc)
                time.sleep(2)
                continue

            if _running:
                time.sleep(config.WORKER_POLL_SECONDS)
    finally:
        _executor.shutdown(wait=True, cancel_futures=True)
        if os.path.exists(pid_file):
            os.remove(pid_file)
        log.info("worker 已退出")


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUNBUFFERED", "1")
    main()
