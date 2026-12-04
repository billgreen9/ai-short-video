"""Temporal Worker：独立进程运行。

启动（在 `pipeline/` 目录下）：`../.venv/bin/python -m app.workflow.worker`
"""
from __future__ import annotations

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor

from temporalio.client import Client
from temporalio.worker import Worker

from ..config import settings
from .activities import (
    expand_story_activity,
    generate_character_assets_activity,
    generate_composition_assets_activity,
    generate_scene_assets_activity,
    generate_shot_lipsync_activity,
    mark_story_failed_activity,
    render_final_activity,
    split_script_activity,
    synthesize_story_audio_activity,
)
from .workflows import ProductionWorkflow

logging.basicConfig(
    level=getattr(logging, settings.log_level, logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("pipeline-worker")


async def main() -> None:
    client = await Client.connect(
        settings.temporal_address,
        namespace=settings.temporal_namespace,
    )
    with ThreadPoolExecutor(max_workers=4) as activity_executor:
        worker = Worker(
            client,
            task_queue=settings.temporal_task_queue,
            workflows=[ProductionWorkflow],
            activities=[
                expand_story_activity,
                split_script_activity,
                generate_character_assets_activity,
                generate_scene_assets_activity,
                generate_composition_assets_activity,
                synthesize_story_audio_activity,
                generate_shot_lipsync_activity,
                render_final_activity,
                mark_story_failed_activity,
            ],
            activity_executor=activity_executor,
            max_concurrent_activities=2,
        )
        logger.info(
            "流水线 Worker 已连接 %s 命名空间 %s 队列 %s",
            settings.temporal_address,
            settings.temporal_namespace,
            settings.temporal_task_queue,
        )
        await worker.run()


if __name__ == "__main__":
    asyncio.run(main())
