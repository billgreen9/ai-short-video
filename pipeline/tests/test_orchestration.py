"""Phase 6 编排：进度 Query、工作流 ID、重试策略、断点复用决策测试。"""
from __future__ import annotations

from types import SimpleNamespace

from app.workflow import workflows
from app.workflow import starter
from app.domain import audio_service


def test_workflow_progress_starts_pending():
    wf = workflows.ProductionWorkflow()
    wf._story_id = 7
    assert wf.progress() == {"story_id": 7, "stage": "pending"}
    wf._set_stage("lipsync")
    assert wf.progress()["stage"] == "lipsync"


def test_retry_policy_excludes_input_and_cancel_errors():
    names = set(workflows.ACTIVITY_RETRY.non_retryable_error_types or [])
    assert "NotFound" in names
    assert "InvalidOutput" in names
    assert "Cancelled" in names
    assert workflows.ACTIVITY_RETRY.maximum_attempts == 3


def test_workflow_id_format():
    assert starter._workflow_id(3) == "pipeline-story-3"


def test_audio_reuse_skips_when_ready_and_not_forced():
    shot = SimpleNamespace(
        shot_id="sh1", dialogue="你好", audio_url="http://x/a.wav", status="READY",
    )
    story = SimpleNamespace(id=3)

    class BoomAdapter:
        def synthesize(self, *a, **k):
            raise AssertionError("复用路径不应调用 TTS")

    outcome = audio_service._produce_shot_audio(
        session=None, story=story, shot=shot, adapter=BoomAdapter(), force=False,
    )
    assert outcome["status"] == "READY"
    assert outcome["reason"] == "reused"
