"""Temporal 客户端启动 / 控制辅助（FastAPI 侧调用）。"""
from __future__ import annotations

import logging
from typing import Any

from temporalio.client import Client, WorkflowHandle

from ..config import settings

log = logging.getLogger(__name__)


def _workflow_id(story_id: int) -> str:
    return f"pipeline-story-{story_id}"


async def get_client() -> Client:
    return await Client.connect(
        settings.temporal_address,
        namespace=settings.temporal_namespace,
    )


async def start_production_workflow(story_id: int) -> str:
    """启动 ProductionWorkflow，返回 workflow_id。"""
    client = await get_client()
    workflow_id = _workflow_id(story_id)
    handle = await client.start_workflow(
        "ProductionWorkflow",
        {"story_id": story_id},
        id=workflow_id,
        task_queue=settings.temporal_task_queue,
    )
    log.info("已启动流水线 workflow story_id=%s workflow_id=%s", story_id, handle.id)
    return handle.id


async def cancel_production_workflow(story_id: int) -> bool:
    """请求取消工作流；工作流不存在 / 已关闭时返回 False。"""
    client = await get_client()
    handle: WorkflowHandle = client.get_workflow_handle(_workflow_id(story_id))
    try:
        await handle.cancel()
        log.info("已请求取消 workflow story_id=%s", story_id)
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("取消 workflow 失败 story_id=%s: %s", story_id, exc)
        return False


async def fetch_workflow_progress(story_id: int) -> dict[str, Any] | None:
    """查询 workflow 的进度 Query；工作流不存在或无 query 时返回 None。"""
    client = await get_client()
    handle: WorkflowHandle = client.get_workflow_handle(_workflow_id(story_id))
    try:
        desc = await handle.describe()
        status = str(desc.status.name)
        progress: dict[str, Any] | None = None
        try:
            progress = await handle.query("progress")
        except Exception:  # noqa: BLE001  旧版本工作流可能没有该 query
            progress = None
        return {"workflow_id": _workflow_id(story_id), "status": status, "progress": progress}
    except Exception as exc:  # noqa: BLE001
        log.warning("查询 workflow 进度失败 story_id=%s: %s", story_id, exc)
        return None
