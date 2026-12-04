"""火山方舟 Seedream 图片生成（同步接口，参考图走统一生成-编辑端点）。"""
import requests

from ... import config
from . import ProviderError, fetch_as_data_url, normalize_area_size

# Seedream 明确像素尺寸的合法区间：总面积 1280x720 ~ 4096x4096
_MIN_AREA = 1280 * 720
_MAX_AREA = 4096 * 4096


def _headers() -> dict:
    if not config.ARK_API_KEY:
        raise ProviderError("未配置 ARK_API_KEY，无法使用火山方舟生成图片")
    return {
        "Authorization": f"Bearer {config.ARK_API_KEY}",
        "Content-Type": "application/json",
    }


def _error_message(payload: dict) -> str:
    error = payload.get("error") or {}
    if isinstance(error, dict):
        message = error.get("message") or error.get("code")
        if message:
            return str(message)
    return str(payload.get("message") or payload)[:500]


def _download(url: str, out_path: str) -> None:
    if not url:
        raise ProviderError("火山方舟任务完成但缺少图片地址")
    try:
        with requests.get(url, stream=True, timeout=300) as response:
            response.raise_for_status()
            with open(out_path, "wb") as fh:
                for chunk in response.iter_content(chunk_size=1 << 16):
                    if chunk:
                        fh.write(chunk)
    except requests.RequestException as exc:
        raise ProviderError(f"火山方舟图片下载失败: {exc}") from exc


def generate(prompt: str, size: str, out_path: str, ref_urls: list[str]) -> str:
    headers = _headers()
    prompt = prompt.strip()
    if not prompt:
        raise ProviderError("提示词为空，请填写提示词或连接文本节点")
    if len(ref_urls) > config.ARK_IMAGE_MAX_REFS:
        raise ProviderError(f"火山方舟最多支持 {config.ARK_IMAGE_MAX_REFS} 张参考图")

    size = normalize_area_size(size, min_area=_MIN_AREA, max_area=_MAX_AREA)
    payload = {
        "model": config.ARK_IMAGE_MODEL,
        "prompt": prompt,
        "size": size,
        "output_format": "png",
        "watermark": False,
    }
    if ref_urls:
        payload["image"] = [fetch_as_data_url(url) for url in ref_urls]

    try:
        response = requests.post(
            f"{config.ARK_BASE_URL}/images/generations",
            headers=headers,
            json=payload,
            timeout=config.ARK_IMAGE_TIMEOUT,
        )
    except requests.RequestException as exc:
        raise ProviderError(f"火山方舟图片生成请求失败: {exc}") from exc

    data = {}
    try:
        data = response.json()
    except ValueError:
        pass
    if response.status_code != 200:
        raise ProviderError(
            f"火山方舟图片生成失败({response.status_code}): {_error_message(data)}"
        )

    items = data.get("data") or []
    if not items or not isinstance(items, list):
        raise ProviderError(f"火山方舟响应缺少图片数据: {response.text[:300]}")
    item = items[0] or {}
    if item.get("error"):
        raise ProviderError(f"火山方舟图片生成失败: {_error_message(item)}")
    url = str(item.get("url") or "")
    if not url:
        raise ProviderError(f"火山方舟响应缺少图片地址: {response.text[:300]}")

    _download(url, out_path)
    return out_path
