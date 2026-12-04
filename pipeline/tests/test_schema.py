"""LLM 结构化输出容错：prompt 字段字符串 → dict 收敛测试。"""
from __future__ import annotations

from app.schemas import CharacterSpec, SceneSpec, SplitScriptResult


def test_scene_background_prompt_string_coerced():
    spec = SceneSpec.model_validate({
        "scene_id": "s1",
        "background_prompt": "周围有其他菜市场摊位、零星行人",
    })
    assert spec.background_prompt == {"text": "周围有其他菜市场摊位、零星行人"}


def test_character_portrait_prompt_string_coerced():
    spec = CharacterSpec.model_validate({
        "char_id": "c1",
        "portrait_prompt": "中年男性，圆脸，短发",
    })
    assert spec.portrait_prompt == {"text": "中年男性，圆脸，短发"}


def test_prompt_dict_passthrough():
    spec = SceneSpec.model_validate({
        "scene_id": "s1",
        "background_prompt": {"text": "夜景", "lighting": "暖黄"},
    })
    assert spec.background_prompt["lighting"] == "暖黄"


def test_split_result_with_string_prompts_validates():
    result = SplitScriptResult.model_validate({
        "title": "测试",
        "characters": [{"char_id": "c1", "portrait_prompt": "人物描述"}],
        "scenes": [{"scene_id": "s1", "background_prompt": "场景描述"}],
        "shots": [],
    })
    assert result.characters[0].portrait_prompt == {"text": "人物描述"}
    assert result.scenes[0].background_prompt == {"text": "场景描述"}
