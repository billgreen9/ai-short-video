"""Phase 2 轻量单测：审核跳过、Prompt 拼装、审核结果归一化（不连网络/数据库）。"""
from __future__ import annotations

from types import SimpleNamespace

from app.adapters.review import ReviewAdapter
from app.config import settings
from app.prompts.image import build_character_prompt, build_composition_prompt, build_scene_prompt


def test_review_skipped_when_disabled(monkeypatch):
    monkeypatch.setattr(settings, "review_enabled", False)
    result = ReviewAdapter().review("CHARACTER", "/tmp/none.png", "测试")
    assert result.passed is True
    assert result.reviewer_model == "skipped"
    assert result.issues == []


def test_review_normalize():
    parsed = {
        "passed": False,
        "score": "65",
        "issues": [{"type": "PROPORTION_ERROR", "description": "比例失调"}],
        "repair_suggestion": ["放大人物", "保持发型"],
    }
    result = ReviewAdapter._normalize(parsed, reviewer_model="qwen-vl", raw={})
    assert result.passed is False
    assert result.score == 65
    assert result.issues[0]["type"] == "PROPORTION_ERROR"
    assert result.repair_suggestion == ["放大人物", "保持发型"]


def test_character_prompt_contains_desc():
    char = SimpleNamespace(
        name="老板", age="中年", appearance="皮肤晒黑", face="方脸",
        hairstyle="短寸头", outfit="灰色汗衫", body="偏瘦", traits="",
    )
    prompt = build_character_prompt(char, ["保持方脸"])
    assert "老板" in prompt
    assert "短寸头" in prompt
    assert "保持方脸" in prompt
    assert "anime" in prompt.lower()


def test_scene_prompt_no_people():
    scene = SimpleNamespace(
        name="街边水果摊", structure="街道", objects="西瓜", lighting="傍晚",
        color="暖色", activity_area="摊位前",
    )
    prompt = build_scene_prompt(scene)
    assert "水果摊" in prompt
    assert "No people" in prompt


def test_composition_prompt():
    shot = SimpleNamespace(
        visual_description="顾客站在摊前", background_description="街边", composition="中景",
        action="问话", expression="疑惑", emotion="轻松", dialogue="",
    )
    prompt = build_composition_prompt(shot, "街边水果摊", ["顾客", "老板"])
    assert "顾客" in prompt and "老板" in prompt
    assert "街边水果摊" in prompt
    assert "reference portrait" in prompt
    assert "Exactly one character in frame" in prompt


def test_speaking_shot_reserves_lipsync_area():
    shot = SimpleNamespace(
        visual_description="老板抬头", background_description="摊位", composition="近景",
        action="招呼", expression="热情", emotion="开心", dialogue="来啦？里边请！",
    )
    prompt = build_composition_prompt(shot, "街边水果摊", ["老板"])
    assert "mouth clearly visible" in prompt
    assert "bust area can be cropped" in prompt
