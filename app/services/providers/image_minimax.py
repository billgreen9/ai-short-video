"""MiniMax H3-Image 官方图片生成 / 改图接口（同步返回图片地址）。"""
import requests

from ... import config
from . import ProviderError, fetch_as_data_url, normalize_area_size

# 官方约束：像素总量 655,360 ~ 20,000,000，宽高比 1:3 ~ 3:1
_MIN_AREA = 655_360
_MAX_AREA = 20_000_000


def _headers() -> dict:
    if not config.MINIMAX_API_KEY:
        raise ProviderError("未配置 MINIMAX_API_KEY，无法使用 MiniMax H3 Image 生成图片")
    return {
        "Authorization": f"Bearer {config.MINIMAX_API_KEY}",
        "Content-Type": "application/json",
    }


def _error_message(payload: dict) -> str:
    error = payload.get("error") or {}
    if isinstance(error, dict):
        message = error.get("message") or error.get("type")
        if message:
            return str(message)
    base_resp = payload.get("base_resp") or {}
    return str(base_resp.get("status_msg") or payload.get("message") or payload)[:500]


def _download(url: str, out_path: str) -> None:
    if not url:
        raise ProviderError("MiniMax H3 Image 任务完成但缺少图片地址")
    try:
        with requests.get(url, stream=True, timeout=300) as response:
            response.raise_for_status()
            with open(out_path, "wb") as fh:
                for chunk in response.iter_content(chunk_size=1 << 16):
                    if chunk:
                        fh.write(chunk)
    except requests.RequestException as exc:
        raise ProviderError(f"MiniMax H3 Image 图片下载失败: {exc}") from exc


def generate(prompt: str, size: str, out_path: str, ref_urls: list[str]) -> str:
    headers = _headers()
    prompt = prompt.strip()
    if not prompt:
        raise ProviderError("提示词为空，请填写提示词或连接文本节点")
    if len(ref_urls) > config.MINIMAX_IMAGE_MAX_REFS:
        raise ProviderError(
            f"MiniMax H3 Image 最多支持 {config.MINIMAX_IMAGE_MAX_REFS} 张参考图"
        )

    # 画布里的尺寸档位远低于官方最小面积，先等比放大到合法区间
    size = normalize_area_size(size, min_area=_MIN_AREA, max_area=_MAX_AREA)
    payload = {
        "model": config.MINIMAX_IMAGE_MODEL,
        "prompt": prompt,
        "size": size,
        "n": 1,
        "response_format": "url",
        "output_format": "png",
    }
    if ref_urls:
        payload["images"] = [
            {"image_url": fetch_as_data_url(url)} for url in ref_urls
        ]

    endpoint = "edits" if ref_urls else "generations"
    try:
        response = requests.post(
            f"{config.MINIMAX_BASE_URL}/v1/images/{endpoint}",
            headers=headers,
            json=payload,
            timeout=config.MINIMAX_IMAGE_TIMEOUT,
        )
    except requests.RequestException as exc:
        raise ProviderError(f"MiniMax H3 Image 请求失败: {exc}") from exc

    data = {}
    try:
        data = response.json()
    except ValueError:
        pass
    if response.status_code != 200:
        raise ProviderError(
            f"MiniMax H3 Image 请求失败({response.status_code}): {_error_message(data)}"
        )

    items = data.get("data") or []
    if not items or not isinstance(items, list):
        raise ProviderError(f"MiniMax H3 Image 响应缺少图片数据: {response.text[:300]}")
    item = items[0] or {}
    if item.get("error"):
        raise ProviderError(f"MiniMax H3 Image 生成失败: {_error_message(item)}")
    url = str(item.get("url") or "")
    if not url:
        raise ProviderError(f"MiniMax H3 Image 响应缺少图片地址: {response.text[:300]}")

    _download(url, out_path)
    return out_path
