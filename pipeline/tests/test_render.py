"""Phase 7 渲染：视频滤镜链构造单测（不触发真实 ffmpeg）。"""
from __future__ import annotations

from pathlib import Path

from app.adapters.media import MediaAdapter
from app.config import settings


def test_static_filter_normalizes_without_zoom(tmp_path: Path):
    out = str(tmp_path / "clip.mp4")
    vf = MediaAdapter._build_video_filter("static", None, out)
    assert f"scale={settings.render_width}:{settings.render_height}" in vf
    # 16 对齐的生图略大于目标，多余像素裁掉而不是加黑边
    assert "crop=" in vf
    assert "pad=" not in vf
    assert "zoompan" not in vf
    assert "drawtext" not in vf


def test_slow_push_adds_zoompan(tmp_path: Path):
    out = str(tmp_path / "clip.mp4")
    vf = MediaAdapter._build_video_filter("slow_push", None, out)
    assert "zoompan" in vf


def test_subtitle_drawtext_uses_textfile(tmp_path: Path):
    out = str(tmp_path / "clip.mp4")
    vf = MediaAdapter._build_video_filter("static", "你好，世界", out)
    assert "drawtext" in vf
    assert "textfile=" in vf
    subtitle_file = Path(out + ".subtitle.txt")
    assert subtitle_file.read_text(encoding="utf-8") == "你好，世界"


def test_subtitle_disabled_omits_drawtext(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "subtitle_enabled", False)
    out = str(tmp_path / "clip.mp4")
    vf = MediaAdapter._build_video_filter("static", "你好", out)
    assert "drawtext" not in vf
