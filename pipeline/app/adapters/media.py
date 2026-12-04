"""媒体处理适配器：ffmpeg / ffprobe 子进程（light 组）。

Phase 5 先用静态图生成静止底片视频（脸不动，只留口型驱动空间）；
时长探测复用 ffprobe，供唇同步与后续拼接对齐。
"""
from __future__ import annotations

import json
import logging
import subprocess

from ..common.errors import ModelError, ToolNotFound
from ..config import settings
from ..tools.runner import ToolGroup, ToolRunner, ToolSpec

log = logging.getLogger(__name__)


class MediaAdapter:
    def __init__(self) -> None:
        self.runner = ToolRunner()
        self.ffmpeg_spec = ToolSpec(
            name="ffmpeg",
            group=ToolGroup.LIGHT,
            interpreter=settings.ffmpeg_bin,
            timeout=settings.ffmpeg_timeout,
        )

    def build_static_video(self, image_path: str, out_path: str, duration: float, fps: int | None = None) -> str:
        """静态图 → 静止底片视频（偶数尺寸，yuv420p）。返回输出路径。"""
        fps = fps or settings.base_video_fps
        if duration <= 0:
            raise ModelError(f"底片时长非法: {duration}")
        import os
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        vf = "scale=trunc(iw/2)*2:trunc(ih/2)*2"
        args = [
            "-y", "-loop", "1", "-framerate", str(fps), "-i", image_path,
            "-t", f"{duration:.3f}", "-vf", vf,
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", out_path,
        ]
        self.runner.run(self.ffmpeg_spec, args, timeout=settings.ffmpeg_timeout)
        if not __import__("pathlib").Path(out_path).exists():
            raise ModelError("底片视频生成失败：输出文件不存在")
        return out_path

    def probe_duration(self, path: str) -> float:
        try:
            proc = subprocess.run(
                [settings.ffprobe_bin, "-v", "error", "-show_entries", "format=duration",
                 "-of", "csv=p=0", path],
                capture_output=True, text=True, timeout=30,
            )
            if proc.returncode != 0:
                raise ModelError(f"ffprobe 失败: {proc.stderr[-200:]}")
            return float(proc.stdout.strip() or 0.0)
        except FileNotFoundError as exc:
            raise ToolNotFound(f"ffprobe 不存在: {settings.ffprobe_bin}") from exc
        except ValueError as exc:
            raise ModelError(f"时长解析失败: {proc.stdout.strip()[:100]}") from exc
