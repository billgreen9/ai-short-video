"""图片生成（flux 引擎）：调用本机 FLUX.2 klein 服务"""
from . import normalize_flux_size, text_ark
from .video_flux import ensure_service, generate_frame


def generate(
    prompt: str,
    size: str,
    out_path: str,
    ref_paths: list[str] | None = None,
    llm_model: str | None = None,
) -> str:
    """生成图片并落盘，返回本地路径。参考图支持多张（多图参考），提示词先转英文。"""
    ensure_service()
    english = text_ark.translate_with_fallback(prompt, llm_model)
    # 遵循 Flux 服务限制：宽高 256~2048，且为 16 的倍数
    return generate_frame(
        english, normalize_flux_size(size, maximum=2048), ref_paths, out_path
    )
