"""视频生成：ffmpeg 运镜兜底（图生视频）"""
import subprocess

from ... import config
from . import ProviderError

# 运镜表达式：先放大 2 倍再 zoompan，避免抖动；用 on（输出帧序号）做线性插值
_MOTION_FILTERS = {
    "zoom_in": ("1+0.15*on/{frames}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
    "zoom_out": ("1.15-0.15*on/{frames}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
    "pan_left": ("1.1", "(iw-iw/zoom)*on/{frames}", "ih/2-(ih/zoom/2)"),
    "pan_right": ("1.1", "(iw-iw/zoom)*(1-on/{frames})", "ih/2-(ih/zoom/2)"),
    "pan_up": ("1.1", "iw/2-(iw/zoom/2)", "(ih-ih/zoom)*on/{frames}"),
    "pan_down": ("1.1", "iw/2-(iw/zoom/2)", "(ih-ih/zoom)*(1-on/{frames})"),
}


def parse_size(size: str | None) -> tuple[int, int]:
    if not size:
        return 768, 1344
    try:
        width, height = (int(part) for part in size.lower().split("x", 1))
    except (ValueError, TypeError) as exc:
        raise ProviderError(f"尺寸格式非法: {size}") from exc
    # H.264 要求偶数宽高
    return max(2, width - width % 2), max(2, height - height % 2)


def build_filter(motion: str, width: int, height: int, fps: int, duration: float) -> str:
    frames = max(1, int(round(fps * duration)))
    zoom_expr, x_expr, y_expr = _MOTION_FILTERS.get(motion, _MOTION_FILTERS["zoom_in"])
    zoom = zoom_expr.format(frames=frames)
    x = x_expr.format(frames=frames)
    y = y_expr.format(frames=frames)

    scale_w, scale_h = width * 2, height * 2
    return (
        f"scale={scale_w}:{scale_h}:force_original_aspect_ratio=increase,"
        f"crop={scale_w}:{scale_h},"
        f"zoompan=z='{zoom}':x='{x}':y='{y}':d=1:s={width}x{height}:fps={fps},"
        f"format=yuv420p"
    )


def generate(
    image_path: str,
    out_path: str,
    motion: str = "zoom_in",
    duration: float = 5,
    fps: int = 20,
    size: str | None = None,
) -> str:
    """把静态图渲染成运镜视频，返回本地路径。"""
    width, height = parse_size(size)
    duration = max(1.0, min(30.0, float(duration)))
    fps = int(fps) if int(fps) in (20, 25, 30) else 20
    vf = build_filter(motion, width, height, fps, duration)

    cmd = [
        config.FFMPEG_BIN,
        "-y",
        "-loop", "1",
        "-i", image_path,
        "-t", f"{duration}",
        "-r", str(fps),
        "-vf", vf,
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-an",
        out_path,
    ]

    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=config.FFMPEG_TIMEOUT
        )
    except subprocess.TimeoutExpired as exc:
        raise ProviderError(f"ffmpeg 渲染超时（{config.FFMPEG_TIMEOUT}s）") from exc

    if result.returncode != 0:
        raise ProviderError(f"ffmpeg 渲染失败: {result.stderr[-500:]}")

    return out_path


def morph(
    start_path: str,
    end_path: str,
    out_path: str,
    duration: float = 5,
    fps: int = 20,
    size: str | None = None,
) -> str:
    """两张图之间做整段交叉过渡，返回本地路径。"""
    width, height = parse_size(size)
    duration = max(1.0, min(30.0, float(duration)))
    fps = int(fps) if int(fps) in (20, 25, 30) else 20

    scale = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},setsar=1,fps={fps}"
    )
    filter_complex = (
        f"[0:v]{scale}[a];[1:v]{scale}[b];"
        f"[a][b]xfade=transition=fade:duration={duration}:offset=0,format=yuv420p[v]"
    )

    cmd = [
        config.FFMPEG_BIN,
        "-y",
        "-loop", "1",
        "-i", start_path,
        "-loop", "1",
        "-i", end_path,
        "-filter_complex", filter_complex,
        "-map", "[v]",
        "-t", f"{duration}",
        "-r", str(fps),
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-an",
        out_path,
    ]

    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=config.FFMPEG_TIMEOUT
        )
    except subprocess.TimeoutExpired as exc:
        raise ProviderError(f"ffmpeg 过渡合成超时（{config.FFMPEG_TIMEOUT}s）") from exc

    if result.returncode != 0:
        raise ProviderError(f"ffmpeg 过渡合成失败: {result.stderr[-500:]}")

    return out_path


def concat(
    clip_paths: list[str],
    out_path: str,
    audio_path: str | None = None,
    fps: int = 30,
) -> str:
    """按顺序拼接多个视频（重编码统一尺寸/帧率），可选混入一条音轨。"""
    from ..storage import probe_media

    if not clip_paths:
        raise ProviderError("没有可合成的视频片段")

    meta = probe_media(clip_paths[0])
    width, height = parse_size(f"{meta['width']}x{meta['height']}" if meta["width"] else None)

    filters = []
    for index in range(len(clip_paths)):
        filters.append(
            f"[{index}:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps}[v{index}]"
        )
    labels = "".join(f"[v{index}]" for index in range(len(clip_paths)))
    filters.append(f"{labels}concat=n={len(clip_paths)}:v=1:a=0[v]")

    cmd = [config.FFMPEG_BIN, "-y"]
    for path in clip_paths:
        cmd += ["-i", path]
    if audio_path:
        cmd += ["-i", audio_path]
    cmd += ["-filter_complex", ";".join(filters), "-map", "[v]"]
    if audio_path:
        cmd += ["-map", f"{len(clip_paths)}:a", "-c:a", "aac", "-shortest"]
    cmd += [
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        out_path,
    ]

    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=config.FFMPEG_TIMEOUT
        )
    except subprocess.TimeoutExpired as exc:
        raise ProviderError(f"ffmpeg 合成超时（{config.FFMPEG_TIMEOUT}s）") from exc

    if result.returncode != 0:
        raise ProviderError(f"ffmpeg 合成失败: {result.stderr[-500:]}")
    return out_path
