"""Temporal Workflow：编排保持确定性，外部调用一律走 Activity。

编排阶段：扩写剧本 → 拆分镜 →（角色图 / 场景图 并行）→ 镜头融合图 → 配音 → 抠图/唇同步。

Phase 6 编排完善：
- 角色 / 场景资产并行调度（image 组互斥锁在 Runner 内串行化，不在 workflow 里假设并发安全）；
- 进度 Query：`progress` 供接口 / Web UI 查询当前阶段；
- 失败兜底：任一 Activity 未恢复时调用 `mark_story_failed` 落库 FAILED 再向上抛；
- 重试策略：指数退避，输入类 / 取消类错误不重试。
"""
from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import CancelledError

with workflow.unsafe.imports_passed_through():
    from ..common.errors import Cancelled, InvalidOutput, NotFound  # noqa: F401

# 输入非法 / 已取消 / 产物不可解析：重试无意义，直接失败
NON_RETRYABLE = [NotFound.__name__, InvalidOutput.__name__, Cancelled.__name__]

ACTIVITY_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=5),
    backoff_coefficient=2.0,
    maximum_attempts=3,
    non_retryable_error_types=NON_RETRYABLE,
)


@workflow.defn(name="ProductionWorkflow")
class ProductionWorkflow:
    def __init__(self) -> None:
        self._stage = "pending"
        self._story_id: int | None = None

    @workflow.query(name="progress")
    def progress(self) -> dict[str, Any]:
        return {"story_id": self._story_id, "stage": self._stage}

    def _set_stage(self, stage: str) -> None:
        self._stage = stage

    @workflow.run
    async def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        story_id = payload["story_id"]
        self._story_id = story_id

        try:
            self._set_stage("expand_script")
            expand_result = await workflow.execute_activity(
                "expand_story",
                story_id,
                start_to_close_timeout=timedelta(minutes=5),
                retry_policy=ACTIVITY_RETRY,
            )

            self._set_stage("split_script")
            split_result = await workflow.execute_activity(
                "split_script",
                story_id,
                start_to_close_timeout=timedelta(minutes=5),
                retry_policy=ACTIVITY_RETRY,
            )

            # 角色图与场景图互不依赖，并行调度；Runner image 组锁保证实际生图串行。
            self._set_stage("assets_char_scene")
            character_future = workflow.start_activity(
                "generate_character_assets",
                story_id,
                start_to_close_timeout=timedelta(minutes=15),
                retry_policy=ACTIVITY_RETRY,
            )
            scene_future = workflow.start_activity(
                "generate_scene_assets",
                story_id,
                start_to_close_timeout=timedelta(minutes=15),
                retry_policy=ACTIVITY_RETRY,
            )
            character_result, scene_result = await asyncio.gather(
                character_future, scene_future
            )

            self._set_stage("compositions")
            composition_result = await workflow.execute_activity(
                "generate_composition_assets",
                story_id,
                start_to_close_timeout=timedelta(minutes=20),
                retry_policy=ACTIVITY_RETRY,
            )

            self._set_stage("audio")
            audio_result = await workflow.execute_activity(
                "synthesize_story_audio",
                story_id,
                start_to_close_timeout=timedelta(minutes=20),
                retry_policy=ACTIVITY_RETRY,
            )

            self._set_stage("lipsync")
            lipsync_result = await workflow.execute_activity(
                "generate_shot_lipsync",
                story_id,
                start_to_close_timeout=timedelta(minutes=30),
                retry_policy=ACTIVITY_RETRY,
            )

            self._set_stage("render")
            render_result = await workflow.execute_activity(
                "render_final",
                story_id,
                start_to_close_timeout=timedelta(minutes=20),
                retry_policy=ACTIVITY_RETRY,
            )

            self._set_stage("completed")
            return {
                "story_id": story_id,
                "status": "completed",
                "expand": expand_result,
                "split": split_result,
                "characters": character_result,
                "scenes": scene_result,
                "compositions": composition_result,
                "audio": audio_result,
                "lipsync": lipsync_result,
                "render": render_result,
            }
        except Exception as exc:  # noqa: BLE001  兜底落库 FAILED，再向上抛给 Temporal
            canceled = isinstance(exc, (Cancelled, CancelledError))
            self._set_stage("canceled" if canceled else "failed")
            if not canceled:
                try:
                    await workflow.execute_activity(
                        "mark_story_failed",
                        story_id,
                        str(exc)[:1000],
                        start_to_close_timeout=timedelta(minutes=1),
                        retry_policy=RetryPolicy(maximum_attempts=1),
                    )
                except Exception:  # noqa: BLE001  标记失败本身失败不覆盖原异常
                    pass
            raise
