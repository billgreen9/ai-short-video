"""Temporal 客户端启动辅助（FastAPI 侧调用）。"""
from __future__ import annotations

import logging

from temporalio.client import Client

from ..config import settings

log = logging.getLogger(__name__)


async def get_client() -> Client:
    return await Client.connect(
        settings.temporal_address,
        namespace=settings.temporal_namespace,
    )


async def start_production_workflow(story_id: int) -> str:
    """启动 ProductionWorkflow，返回 workflow_id。"""
    client = await get_client()
    workflow_id = f"pipeline-story-{story_id}"
    handle = await client.start_workflow(
        "ProductionWorkflow",
        {"story_id": story_id},
        id=workflow_id,
        task_queue=settings.temporal_task_queue,
    )
    log.info("已启动流水线 workflow story_id=%s workflow_id=%s", story_id, handle.id)
    return handle.id
