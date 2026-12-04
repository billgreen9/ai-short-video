"""Temporal Workflow：编排保持确定性，外部调用一律走 Activity。

Phase 1 骨架：扩写剧本 -> 拆分镜 / 角色 / 场景。后续生图、TTS、抠图、唇同步、
合成等阶段以新 Activity 接入本工作流或其子工作流，不在 workflow 代码里跑阻塞 IO。
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from ..common.errors import PipelineError  # noqa: F401

ACTIVITY_RETRY = RetryPolicy(maximum_attempts=2)


@workflow.defn(name="ProductionWorkflow")
class ProductionWorkflow:
    @workflow.run
    async def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        story_id = payload["story_id"]

        expand_result = await workflow.execute_activity(
            "expand_story",
            story_id,
            start_to_close_timeout=timedelta(minutes=5),
            retry_policy=ACTIVITY_RETRY,
        )

        split_result = await workflow.execute_activity(
            "split_script",
            story_id,
            start_to_close_timeout=timedelta(minutes=5),
            retry_policy=ACTIVITY_RETRY,
        )

        character_result = await workflow.execute_activity(
            "generate_character_assets",
            story_id,
            start_to_close_timeout=timedelta(minutes=15),
            retry_policy=ACTIVITY_RETRY,
        )

        scene_result = await workflow.execute_activity(
            "generate_scene_assets",
            story_id,
            start_to_close_timeout=timedelta(minutes=15),
            retry_policy=ACTIVITY_RETRY,
        )

        composition_result = await workflow.execute_activity(
            "generate_composition_assets",
            story_id,
            start_to_close_timeout=timedelta(minutes=20),
            retry_policy=ACTIVITY_RETRY,
        )

        audio_result = await workflow.execute_activity(
            "synthesize_story_audio",
            story_id,
            start_to_close_timeout=timedelta(minutes=20),
            retry_policy=ACTIVITY_RETRY,
        )

        lipsync_result = await workflow.execute_activity(
            "generate_shot_lipsync",
            story_id,
            start_to_close_timeout=timedelta(minutes=30),
            retry_policy=ACTIVITY_RETRY,
        )

        return {
            "story_id": story_id,
            "status": "lipsync_ready",
            "expand": expand_result,
            "split": split_result,
            "characters": character_result,
            "scenes": scene_result,
            "compositions": composition_result,
            "audio": audio_result,
            "lipsync": lipsync_result,
        }
