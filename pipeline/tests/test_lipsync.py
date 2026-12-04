"""Phase 5 抠图 / 唇同步 / 媒体工具单元测试（不连数据库、不跑真实模型）。"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.adapters.matting import MattingResult
from app.adapters.media import MediaAdapter
from app.common.errors import ModelError
from app.config import settings
from app.domain import lip_service


def test_config_defaults():
    assert settings.lip_sync_enabled is True
    assert settings.base_video_fps == 25
    assert settings.rembg_model == "birefnet-general"
    assert settings.matting_timeout > 0
    assert settings.lipsync_timeout > 0


def test_matting_result_dataclass():
    result = MattingResult(
        person_path="p.png", mask_path="m.png", bbox=[10, 20, 110, 120], width=200, height=300,
    )
    assert result.bbox == [10, 20, 110, 120]
    assert result.width == 200


def test_static_video_duration_rejects_nonpositive(tmp_path):
    media = MediaAdapter()
    with pytest.raises(ModelError):
        media.build_static_video("in.png", str(tmp_path / "out.mp4"), 0.0)
    with pytest.raises(ModelError):
        media.build_static_video("in.png", str(tmp_path / "out.mp4"), -1.0)


def test_process_shot_skips_no_dialogue():
    shot = SimpleNamespace(shot_id="sh1", dialogue="  ", status="")
    outcome = lip_service._process_shot(
        session=None,
        story=SimpleNamespace(id=1),
        shot=shot,
        matting=object(),
        media=object(),
        lipsync=object(),
    )
    assert outcome["status"] == "SKIPPED"
    assert outcome["reason"] == "no_dialogue"


def test_process_shot_pending_without_composition():
    shot = SimpleNamespace(
        shot_id="sh1", dialogue="你好", current_asset_id=None, status="",
    )
    outcome = lip_service._process_shot(
        session=None,
        story=SimpleNamespace(id=1),
        shot=shot,
        matting=object(),
        media=object(),
        lipsync=object(),
    )
    assert outcome["status"] == "PENDING"
    assert outcome["reason"] == "no_composition"
