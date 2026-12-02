"""Provider 层：所有模型/媒体能力的统一出口"""


class ProviderError(Exception):
    """下游推理或媒体处理失败"""


def _parse_size(size: str) -> tuple[int, int] | None:
    try:
        width, height = (
            int(part) for part in size.lower().replace("*", "x").split("x", 1)
        )
    except ValueError:
        return None
    return width, height


def snap_size(size: str, *, step: int = 16, minimum: int = 256, maximum: int = 2048) -> str:
    """把宽高取整到 step 的倍数并夹在 [minimum, maximum] 内（非标准尺寸自动纠正）。"""
    parsed = _parse_size(size)
    if parsed is None or min(parsed) <= 0:
        return size

    def _snap(value: int) -> int:
        return max(minimum, min(maximum, (value + step // 2) // step * step))

    width, height = parsed
    return f"{_snap(width)}x{_snap(height)}"


def normalize_flux_size(size: str, *, maximum: int = 1024) -> str:
    """等比缩放到 Flux 支持的范围，再把宽高取整为 16 的倍数。"""
    parsed = _parse_size(size)
    if parsed is None:
        return size
    width, height = parsed

    scale = 1.0
    if min(width, height) < 256:
        scale = 256 / min(width, height)
    if max(width, height) * scale > maximum:
        scale = maximum / max(width, height)

    def _fix(value: float) -> int:
        return int((value * scale + 8) // 16 * 16)

    return f"{_fix(width)}x{_fix(height)}"
