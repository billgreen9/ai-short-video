"""节点执行、整图执行、状态查询与 SSE 推送"""
import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from .. import config, db
from ..errors import ApiError
from ..services import runs as runs_service
from .schemas import PurgeFilesRequest, RunNodeRequest

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["runs"])


def _graph_json(graph_id: int) -> dict:
    row = db.fetch_one(
        "SELECT graph_json FROM sv_graph WHERE id = %s AND deleted_at IS NULL", (graph_id,)
    )
    if row is None:
        raise ApiError("GRAPH_NOT_FOUND", "画布不存在", 404)
    return row["graph_json"]


def _serialize_run(row: dict) -> dict:
    return {
        "run_id": row["id"],
        "node_id": row["node_id"],
        "node_type": row["node_type"],
        "status": row["status"],
        "provider": row.get("provider"),
        "provider_task_id": row.get("provider_task_id"),
        "provider_status": row.get("provider_status"),
        "output": row.get("output"),
        "error": row.get("error"),
        "elapsed_ms": row.get("elapsed_ms"),
        "updated_at": row.get("updated_at"),
    }


@router.post("/graphs/{graph_id}/nodes/{node_id}/run", status_code=202)
def run_node(graph_id: int, node_id: str, payload: RunNodeRequest | None = None) -> dict:
    graph = _graph_json(graph_id)
    force = bool(payload.force) if payload else False
    run, skipped = runs_service.create_single_run(graph_id, graph, node_id, force)
    return {"run_id": run["id"], "status": run["status"], "skipped": skipped}


@router.post("/graphs/{graph_id}/run", status_code=202)
def run_graph(graph_id: int) -> dict:
    graph = _graph_json(graph_id)
    group_id = f"rg_{datetime.now().strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:6]}"
    created = runs_service.plan_graph_run(graph_id, graph, group_id)
    return {"group_id": group_id, "runs": created}


@router.post("/graphs/{graph_id}/nodes/{node_id}/cancel")
def cancel_node(graph_id: int, node_id: str) -> dict:
    return runs_service.cancel_active_run(graph_id, node_id)


@router.get("/graphs/{graph_id}/runs/latest")
def latest_runs(graph_id: int) -> dict:
    rows = runs_service.latest_runs_by_node(graph_id)
    counts = runs_service.succeeded_counts(graph_id)
    return {
        "items": [
            {**_serialize_run(row), "history_count": counts.get(row["node_id"], 0)}
            for row in rows.values()
        ],
        "server_time": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/graphs/{graph_id}/nodes/{node_id}/history")
def node_history(graph_id: int, node_id: str) -> dict:
    rows = runs_service.succeeded_runs(graph_id, node_id)
    return {"items": [_serialize_run(row) for row in rows]}


@router.delete("/graphs/{graph_id}/nodes/{node_id}/history/{run_id}")
def delete_history_run(
    graph_id: int, node_id: str, run_id: int, delete_files: bool = False
) -> dict:
    return runs_service.delete_succeeded_run(graph_id, node_id, run_id, delete_files)


@router.post("/graphs/{graph_id}/nodes/{node_id}/purge-files")
def purge_node_files(
    graph_id: int, node_id: str, payload: PurgeFilesRequest | None = None
) -> dict:
    graph = _graph_json(graph_id)
    extra = payload.asset_urls if payload else []
    return runs_service.purge_node_files(graph_id, graph, node_id, extra)


@router.get("/runs/{run_id}")
def get_run(run_id: int) -> dict:
    row = runs_service.get_run(run_id)
    if row is None:
        raise ApiError("RUN_NOT_FOUND", "任务不存在", 404)
    return _serialize_run(row)


def _parse_since(raw: str | None) -> datetime:
    if not raw:
        return datetime.now(timezone.utc)
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return datetime.now(timezone.utc)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


@router.get("/graphs/{graph_id}/events")
async def stream_events(graph_id: int, request: Request, since: str | None = None):
    """SSE：worker 是独立进程，这里用 DB 轮询把变更推给前端。"""
    cursor_time = _parse_since(since)

    async def generator():
        last = cursor_time
        since_heartbeat = 0.0
        yield "retry: 3000\n\n"
        while True:
            if await request.is_disconnected():
                break
            rows = await run_in_threadpool(runs_service.changed_runs_since, graph_id, last)
            for row in rows:
                if row["updated_at"] > last:
                    last = row["updated_at"]
                payload = json.dumps(_serialize_run(row), ensure_ascii=False, default=str)
                yield f"event: node.updated\ndata: {payload}\n\n"

            since_heartbeat += config.SSE_POLL_SECONDS
            if since_heartbeat >= config.SSE_HEARTBEAT_SECONDS:
                since_heartbeat = 0.0
                yield ": ping\n\n"

            await asyncio.sleep(config.SSE_POLL_SECONDS)

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
