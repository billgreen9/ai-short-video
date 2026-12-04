"""Phase 1 基础校验：JSON 抽取、Schema 默认值、配置加载。"""
from __future__ import annotations

from app.common.jsonutil import parse_json
from app.schemas import SplitScriptResult


def test_parse_json_plain():
    assert parse_json('{"a": 1}') == {"a": 1}


def test_parse_json_fenced():
    text = '好的，结果如下：\n```json\n{"b": "x"}\n```'
    assert parse_json(text) == {"b": "x"}


def test_split_script_defaults():
    result = SplitScriptResult.model_validate({"shots": []})
    assert result.global_style == "真人写实"
    assert result.characters == []
    assert result.scenes == []


def test_settings_loads_ark_credentials():
    from app.config import settings

    assert settings.ark_model
    # 凭证从 ai-writer/.env 读到（CI/无凭证环境可放宽）
    assert settings.ark_base_url.startswith("https://")
