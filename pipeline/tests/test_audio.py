"""Phase 4 配音 / 时长决策单元测试（不连数据库）。"""
from __future__ import annotations

from types import SimpleNamespace

from app.config import settings
from app.domain import audio_service


def _char(voice=None, traits="", personality="", appearance=""):
    return SimpleNamespace(
        voice=voice or {}, traits=traits, personality=personality, appearance=appearance,
    )


def test_motion_silent():
    motion, multi = audio_service._decide_motion(0.0, False)
    assert motion == "static" and multi is False


def test_motion_short():
    motion, multi = audio_service._decide_motion(2.4, True)
    assert motion == "static" and multi is False


def test_motion_mid():
    motion, multi = audio_service._decide_motion(5.0, True)
    assert motion == "slow_push" and multi is False


def test_motion_long():
    motion, multi = audio_service._decide_motion(9.5, True)
    assert motion == "pan" and multi is True


def test_resolve_voice_explicit_id():
    char = _char(voice={"gender": "male", "voice_id": "zh_male_m191_uranus_bigtts"})
    voice, gender = audio_service._resolve_voice(char)
    assert voice == "zh_male_m191_uranus_bigtts"
    assert gender == "male"


def test_resolve_voice_male_default():
    char = _char(voice={"gender": "male"})
    voice, gender = audio_service._resolve_voice(char)
    assert voice == settings.default_voice_male
    assert gender == "male"


def test_resolve_voice_female_default():
    char = _char(voice={"gender": "女"})
    voice, gender = audio_service._resolve_voice(char)
    assert voice == settings.default_voice_female
    assert gender == "female"


def test_resolve_voice_neutral_from_text():
    char = _char(traits="性格沉稳")
    voice, gender = audio_service._resolve_voice(char)
    assert voice == settings.default_voice_neutral
    assert gender == "neutral"
