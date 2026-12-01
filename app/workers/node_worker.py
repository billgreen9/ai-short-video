"""节点执行 worker：独立进程运行，主服务重启不打断在跑任务"""
import logging
import os
import signal
import time

from psycopg.types.json import Jsonb

from .. import config, db
from ..services import queue
from ..services.executor import execute_run
from ..services.runs import claim_run, fail_stale_runs, finish_run, get_run, pending_runs

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [worker] %(levelname)s %(message)s",
)
log = logging.getLogger("worker")

_running = True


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
    from ..services.node_specs import get_spec

    spec = get_spec(run["node_type"])
    return (spec or {}).get("concurrency", "default")


def _handle(run: dict) -> None:
    state, reason = _dependencies_state(run)
    if state == "wait":
        return
    if state == "failed":
        finish_run(run["id"], "failed", error=reason)
        log.info("run %s 上游失败，标记失败: %s", run["id"], reason)
        return

    group = _concurrency_group(run)
    if not queue.try_acquire(group):
        return

    try:
        claimed = claim_run(run["id"])
        if claimed is None:
            return
        started = time.time()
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
            WHERE id = %s
            """,
            (Jsonb(output), provider, elapsed, claimed["id"]),
        )
        log.info("run %s 完成 (%.1fs) -> %s", claimed["id"], elapsed / 1000, output.get("url"))
    finally:
        queue.release(group)


def main() -> None:
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    db.init_pool()
    pid_file = os.path.join(config.PROJECT_ROOT, ".worker.pid")
    with open(pid_file, "w", encoding="utf-8") as fh:
        fh.write(str(os.getpid()))
    log.info("worker 启动 (PID %s)，轮询间隔 %.1fs", os.getpid(), config.WORKER_POLL_SECONDS)

    try:
        while _running:
            try:
                fail_stale_runs(config.RUN_STALE_SECONDS)
                for run in pending_runs(config.WORKER_BATCH):
                    if not _running:
                        break
                    _handle(run)
            except Exception as exc:  # noqa: BLE001
                log.exception("worker 轮询异常: %s", exc)
                time.sleep(2)
                continue

            if _running:
                time.sleep(config.WORKER_POLL_SECONDS)
    finally:
        if os.path.exists(pid_file):
            os.remove(pid_file)
        log.info("worker 已退出")


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUNBUFFERED", "1")
    main()
