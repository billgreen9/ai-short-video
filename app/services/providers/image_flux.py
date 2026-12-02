"""图片生成（flux 引擎）：调用本机 FLUX.2 klein 服务"""
from . import normalize_flux_size
from .video_flux import ensure_service, generate_frame


def generate(prompt: str, size: str, out_path: str, ref_path: str | None = None) -> str:
    """生成图片并落盘，返回本地路径。带 ref_path 时走指令改图（参考图 + 提示词）。"""
    ensure_service()
    # 遵循 Flux 服务限制：宽高 256~2048，且为 16 的倍数
    return generate_frame(prompt, normalize_flux_size(size, maximum=2048), ref_path, out_path)
