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
    assert result.global_style == "日式赛璐璐动漫"
    assert result.characters == []
    assert result.scenes == []


def test_settings_loads_ark_credentials():
    from app.config import settings

    assert settings.ark_model
    # 凭证从 ai-writer/.env 读到（CI/无凭证环境可放宽）
    assert settings.ark_base_url.startswith("https://")


def test_derive_sizes_from_video_target():
    from app.config import derive_sizes

    # 锁定档位：360x640 + BUST_RATIO 0.6 + CHAR_RATIO 0.75
    plan = derive_sizes("360x640")
    assert plan["video"] == "360x640"
    assert plan["fusion"] == plan["scene"] == "368x640"   # 目标向上取 16 倍数
    assert plan["character"] == "368x480"                 # 0.75F，3:4
    assert plan["bust"] == plan["talking"] == "288x384"   # 0.60F，3:4
    for key in ("fusion", "scene", "character"):
        w, h = (int(v) for v in plan[key].split("x"))
        assert w % 16 == 0 and h % 16 == 0
    bw, bh = (int(v) for v in plan["bust"].split("x"))
    fw, fh = (int(v) for v in plan["fusion"].split("x"))
    assert bw % 2 == 0 and bh % 2 == 0 and bw <= fw and bh <= fh

    hd = derive_sizes("480x854")
    assert hd["fusion"] == "480x864" and hd["bust"] == "392x520"
    assert derive_sizes("480x854", bust_ratio=0.5)["bust"] == "328x432"
    # 硬上限只收缩生图，成片目标不变
    capped = derive_sizes("480x854", max_side=640)
    assert capped["video"] == "480x854" and capped["fusion"] == "352x640"


def test_settings_sizes_follow_video_target(monkeypatch):
    from app.config import load_settings

    for key in ("VIDEO_TARGET", "IMAGE_MAX_SIDE", "CHAR_RATIO", "BUST_RATIO",
                "CHAR_SIZE", "SCENE_SIZE", "COMP_SIZE", "BUST_SIZE",
                "RENDER_WIDTH", "RENDER_HEIGHT"):
        monkeypatch.delenv(key, raising=False)

    sd = load_settings()
    assert (sd.render_width, sd.render_height) == (360, 640)
    assert (sd.comp_size, sd.scene_size, sd.char_size, sd.bust_size) == (
        "368x640", "368x640", "368x480", "288x384")

    monkeypatch.setenv("VIDEO_TARGET", "480x854")
    hd = load_settings()
    assert (hd.render_width, hd.render_height) == (480, 854)
    assert hd.comp_size == "480x864" and hd.bust_size == "392x520"

    monkeypatch.setenv("BUST_RATIO", "0.5")
    smaller = load_settings()
    assert smaller.bust_size == "328x432" and smaller.comp_size == "480x864"

