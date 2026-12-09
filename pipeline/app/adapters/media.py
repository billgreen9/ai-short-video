"""媒体处理适配器：ffmpeg / ffprobe 子进程（light 组）。

Phase 5 先用静态图生成静止底片视频（脸不动，只留口型驱动空间）；
时长探测复用 ffprobe，供唇同步与后续拼接对齐。
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
from pathlib import Path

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

    def probe_size(self, path: str) -> tuple[int, int]:
        """探测图片像素宽高（通用 png/jpg，供框选裁剪换算）。"""
        try:
            proc = subprocess.run(
                [settings.ffprobe_bin, "-v", "error", "-select_streams", "v:0",
                 "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", path],
                capture_output=True, text=True, timeout=30,
            )
            if proc.returncode != 0:
                raise ModelError(f"ffprobe 尺寸探测失败: {proc.stderr[-200:]}")
            w_s, h_s = proc.stdout.strip().split("x", 1)
            return int(w_s), int(h_s)
        except FileNotFoundError as exc:
            raise ToolNotFound(f"ffprobe 不存在: {settings.ffprobe_bin}") from exc
        except ValueError as exc:
            raise ModelError(f"尺寸解析失败: {proc.stdout.strip()[:100]}") from exc

    # ---- Phase 7 最终渲染 ----

    @staticmethod
    def _build_video_filter(motion: str, subtitle: str | None, out_path: str) -> str:
        """构造视频滤镜链（标准化 + 运镜 + 字幕），抽离以便单测。"""
        fps = settings.base_video_fps
        w, h = settings.render_width, settings.render_height
        vf: list[str] = [
            # 生图按 16 对齐会略大于目标（如 368×640 → 360×640），统一裁掉溢出而非加黑边
            f"scale={w}:{h}:force_original_aspect_ratio=increase",
            f"crop={w}:{h}",
            "setsar=1",
        ]
        if motion == "slow_push":
            vf.append(
                f"zoompan=z='min(1.0+0.0012*on,1.08)':"
                f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                f"d=1:s={w}x{h}:fps={fps}"
            )

        if settings.subtitle_enabled and subtitle and subtitle.strip():
            txt_path = out_path + ".subtitle.txt"
            Path(txt_path).write_text(subtitle.strip(), encoding="utf-8")
            vf.append(
                f"drawtext=fontfile='{settings.subtitle_font}':textfile='{txt_path}':"
                f"fontsize={settings.subtitle_fontsize}:fontcolor={settings.subtitle_color}:"
                f"borderw=2:bordercolor={settings.subtitle_outlinecolor}:"
                f"x=(w-text_w)/2:y=h-{settings.subtitle_margin_v}"
            )
        return ",".join(vf)

    def crop_image(self, src_path: str, out_path: str, box: tuple[int, int, int, int]) -> str:
        """按框裁剪静态图（x, y, w, h 为源图像素）。

        用 ffmpeg 而非 Pillow：本机 venv 无图像库，且裁剪天然属于 light 组串行链路。
        """
        x, y, w, h = box
        if w <= 0 or h <= 0:
            raise ModelError(f"裁剪框非法: {box}")
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        args = [
            "-y", "-i", src_path,
            "-vf", f"crop={int(w)}:{int(h)}:{int(x)}:{int(y)}",
            "-frames:v", "1", out_path,
        ]
        self.runner.run(self.ffmpeg_spec, args, timeout=settings.ffmpeg_timeout)
        if not Path(out_path).exists():
            raise ModelError("胸像裁剪失败：输出文件不存在")
        return out_path

    def to_wav(self, src_path: str, out_path: str, *, rate: int = 16000, channels: int = 1) -> str:
        """转 16k 单声道 WAV（数字人唇驱动输入格式）。"""
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        args = ["-y", "-i", src_path, "-ar", str(rate), "-ac", str(channels), "-c:a", "pcm_s16le", out_path]
        self.runner.run(self.ffmpeg_spec, args, timeout=settings.ffmpeg_timeout)
        if not Path(out_path).exists():
            raise ModelError("音频转换失败：输出文件不存在")
        return out_path

    def render_clip(
        self,
        *,
        source_path: str,
        source_is_video: bool,
        audio_path: str | None,
        duration: float,
        motion: str = "static",
        subtitle: str | None = None,
        out_path: str,
    ) -> str:
        """单镜头 CLIP：标准化尺寸/帧率 + 运镜 + 字幕烧录 + 台词音频混流 + 时长对齐。

        source_is_video=True 时 source 为 TALKING 人头视频；否则为融合底图（静态底片）。
        audio_path 为空时补静音轨，保证拼接时音轨统一。
        """
        if duration <= 0:
            raise ModelError(f"镜头时长非法: {duration}")
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        fps = settings.base_video_fps
        w, h = settings.render_width, settings.render_height

        inputs: list[str] = []
        if source_is_video:
            inputs += ["-i", source_path]
        else:
            inputs += ["-loop", "1", "-framerate", str(fps), "-i", source_path]

        if audio_path:
            inputs += ["-i", audio_path]
        else:
            inputs += ["-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono"]

        vf_chain = self._build_video_filter(motion, subtitle, out_path)

        delay_ms = int(settings.pre_roll * 1000)
        if audio_path:
            af = (
                f"[1:a]adelay={delay_ms}|{delay_ms},apad,"
                f"atrim=0:{duration:.3f},"
                f"aformat=sample_rates=44100:channel_layouts=stereo[a]"
            )
        else:
            af = (
                f"[1:a]apad,atrim=0:{duration:.3f},"
                f"aformat=sample_rates=44100:channel_layouts=stereo[a]"
            )
        filter_complex = f"[0:v]{vf_chain}[v];{af}"

        args = [
            "-y", *inputs,
            "-filter_complex", filter_complex,
            "-map", "[v]", "-map", "[a]",
            "-t", f"{duration:.3f}",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(fps),
            "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart", out_path,
        ]
        self.runner.run(self.ffmpeg_spec, args, timeout=settings.ffmpeg_timeout)
        if not Path(out_path).exists():
            raise ModelError("CLIP 渲染失败：输出文件不存在")
        return out_path

    def _feather_mask(self, bw: int, bh: int, feather: int) -> str:
        """软边遮罩（按框尺寸缓存）：回贴时只留中间说话区，四边渐隐，避免融合底图和
        口型视频边缘色差形成一块硬边矩形。"""
        d = settings.media_root / "_masks"
        d.mkdir(parents=True, exist_ok=True)
        mask = d / f"feather_{bw}x{bh}_{feather}.png"
        if mask.exists():
            return str(mask)
        args = [
            "-y", "-f", "lavfi", "-i", f"color=white:s={bw}x{bh}", "-frames:v", "1",
            "-vf",
            f"format=gray,geq=lum='255*min(1,min(min(X,{bw}-1-X),min(Y,{bh}-1-Y))/{feather})'",
            str(mask),
        ]
        self.runner.run(self.ffmpeg_spec, args, timeout=settings.ffmpeg_timeout)
        if not mask.exists():
            raise ModelError("软边遮罩生成失败")
        return str(mask)

    def render_composite_clip(
        self,
        *,
        base_image_path: str,
        overlay_video_path: str,
        box: tuple[int, int, int, int],
        canvas: tuple[int, int],
        audio_path: str | None,
        duration: float,
        out_path: str,
        subtitle: str | None = None,
    ) -> str:
        """说话胸像视频回贴到融合底图 → 目标尺寸成片。

        先在融合图像素空间叠回说话区（bust_box 就是该空间的原生坐标），
        再统一缩裁到 render 尺寸，避免框坐标二次换算产生的错位与抖动。
        """
        if duration <= 0:
            raise ModelError(f"镜头时长非法: {duration}")
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        fps = settings.base_video_fps
        cw, ch = canvas
        bx, by, bw, bh = box
        if bw <= 0 or bh <= 0:
            raise ModelError(f"说话区域框非法: {box}")

        chain = [
            f"[0:v]scale={cw}:{ch}:force_original_aspect_ratio=increase,crop={cw}:{ch},setsar=1[base]",
            f"[1:v]scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh}[raw]",
            # 口型视频是对着原始配音生成的，嘴从第 0 帧就在动；音轨有 pre_roll 静音垫，
            # 视频必须用首帧同样延迟，否则成片嘴型比声音早 0.3s。
            f"[raw]tpad=start_mode=clone:start_duration={settings.pre_roll:.3f}[tb]",
            f"[3:v]format=gray[mk]",
            "[tb][mk]alphamerge[ta]",
            f"[base][ta]overlay={bx}:{by}:shortest=0:format=auto[mix]",
            f"[mix]{self._build_video_filter('static', subtitle, out_path)}[outv]",
        ]
        delay_ms = int(settings.pre_roll * 1000)
        if audio_path:
            chain.append(
                f"[2:a]adelay={delay_ms}|{delay_ms},apad,atrim=0:{duration:.3f},"
                f"aformat=sample_rates=44100:channel_layouts=stereo[a]"
            )
        else:
            chain.append(f"[2:a]apad,atrim=0:{duration:.3f},aformat=sample_rates=44100:channel_layouts=stereo[a]")

        feather = max(6, int(round(min(bw, bh) * 0.06 / 2) * 2))
        mask_path = self._feather_mask(bw, bh, feather)
        # 输入顺序固定 0=底图 1=口型视频 2=配音 3=软边遮罩（遮罩放最后，音轨索引不用跟着挪）
        inputs = [
            "-loop", "1", "-framerate", str(fps), "-i", base_image_path,
            "-i", overlay_video_path,
        ]
        if audio_path:
            inputs += ["-i", audio_path]
        else:
            inputs += ["-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono"]
        inputs += ["-loop", "1", "-framerate", str(fps), "-i", mask_path]

        args = [
            "-y", *inputs,
            "-filter_complex", ";".join(chain),
            "-map", "[outv]", "-map", "[a]",
            "-t", f"{duration:.3f}",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(fps),
            "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart", out_path,
        ]
        self.runner.run(self.ffmpeg_spec, args, timeout=settings.ffmpeg_timeout)
        if not Path(out_path).exists():
            raise ModelError("回贴成片失败：输出文件不存在")
        return out_path

    def concat_clips(self, clip_paths: list[str], out_path: str) -> str:
        """多镜头 CLIP 拼接为成片（统一重编码，保证参数一致）。"""
        if not clip_paths:
            raise ModelError("没有可拼接的镜头 CLIP")
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        list_path = out_path + ".list"
        lines = [f"file '{p}'" for p in clip_paths]
        Path(list_path).write_text("\n".join(lines) + "\n", encoding="utf-8")

        args = [
            "-y", "-f", "concat", "-safe", "0", "-i", list_path,
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(settings.base_video_fps),
            "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart", out_path,
        ]
        self.runner.run(self.ffmpeg_spec, args, timeout=settings.ffmpeg_timeout)
        if not Path(out_path).exists():
            raise ModelError("成片拼接失败：输出文件不存在")
        return out_path
