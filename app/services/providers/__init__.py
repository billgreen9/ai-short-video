"""Provider 层：所有模型/媒体能力的统一出口"""


class ProviderError(Exception):
    """下游推理或媒体处理失败"""


def normalize_flux_size(size: str, *, maximum: int = 1024) -> str:
    """等比缩放到 Flux 支持的范围，再把宽高取整为 16 的倍数。"""
    try:
        width, height = (int(part) for part in size.lower().split("x", 1))
    except ValueError:
        return size

    scale = 1.0
    if min(width, height) < 256:
        scale = 256 / min(width, height)
    if max(width, height) * scale > maximum:
        scale = maximum / max(width, height)

    def _fix(value: float) -> int:
        return int((value * scale + 8) // 16 * 16)

    return f"{_fix(width)}x{_fix(height)}"
