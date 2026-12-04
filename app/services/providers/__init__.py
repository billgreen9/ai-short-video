"""Provider 层：所有模型/媒体能力的统一出口"""
import base64
import ipaddress
import math
import mimetypes
from urllib.parse import urlparse

import requests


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


def normalize_area_size(
    size: str, *, min_area: int, max_area: int, step: int = 16
) -> str:
    """等比缩放使像素总量落在 [min_area, max_area]，宽高取整为 step 的倍数。"""
    parsed = _parse_size(size)
    if parsed is None or min(parsed) <= 0:
        return size
    width, height = parsed
    area = width * height
    if min_area <= area <= max_area:
        return f"{width}x{height}"

    if area < min_area:
        factor = math.sqrt(min_area / area)
        _round = math.ceil
    else:
        factor = math.sqrt(max_area / area)
        _round = math.floor

    def _fix(value: int) -> int:
        return max(step, _round(value * factor / step) * step)

    fixed_w, fixed_h = _fix(width), _fix(height)
    return f"{fixed_w}x{fixed_h}"


def fetch_as_data_url(url: str) -> str:
    """云端供应商访问不到本机素材时，把图片转成 data URL 再提交。"""
    if url.startswith("data:"):
        return url
    host = urlparse(url).hostname or ""
    local = host.lower() in {"localhost", "0.0.0.0", "::1"}
    if not local:
        try:
            local = ipaddress.ip_address(host).is_private
        except ValueError:
            local = False
    if not local:
        return url
    try:
        response = requests.get(url, timeout=60)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise ProviderError(f"读取参考图失败: {exc}") from exc
    mime = response.headers.get("Content-Type", "").split(";", 1)[0]
    if not mime.startswith("image/"):
        mime = mimetypes.guess_type(urlparse(url).path)[0] or "image/png"
    encoded = base64.b64encode(response.content).decode("ascii")
    return f"data:{mime};base64,{encoded}"
