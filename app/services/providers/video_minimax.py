"""MiniMax H3 官方视频生成 API：创建、查询与下载均不阻塞轮询 worker。"""
import base64
import ipaddress
import mimetypes
from urllib.parse import urlparse

import requests

from ... import config
from . import ProviderError

_ALLOWED_RATIOS = {"21:9", "16:9", "4:3", "1:1", "3:4", "9:16"}


def _headers() -> dict:
    if not config.MINIMAX_API_KEY:
        raise ProviderError("未配置 MINIMAX_API_KEY，无法使用 MiniMax H3 生成视频")
    return {
        "Authorization": f"Bearer {config.MINIMAX_API_KEY}",
        "Content-Type": "application/json",
    }


def _json(response: requests.Response) -> dict:
    try:
        return response.json()
    except ValueError:
        return {}


def _error_message(payload: dict) -> str:
    error = payload.get("error") or {}
    if isinstance(error, dict):
        message = error.get("message") or error.get("type")
        if message:
            return str(message)
    base_resp = payload.get("base_resp") or {}
    return str(base_resp.get("status_msg") or payload.get("message") or payload)[:500]


def _is_local_url(url: str) -> bool:
    host = urlparse(url).hostname or ""
    if host.lower() in {"localhost", "0.0.0.0", "::1"}:
        return True
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return False


def _image_url(url: str) -> str:
    """MiniMax 无法访问本机素材时，将图片转为官方支持的 data URL。"""
    if url.startswith("data:") or not _is_local_url(url):
        return url
    try:
        response = requests.get(url, timeout=60)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise ProviderError(f"读取 MiniMax 参考图失败: {exc}") from exc
    mime = response.headers.get("Content-Type", "").split(";", 1)[0]
    if not mime.startswith("image/"):
        mime = mimetypes.guess_type(urlparse(url).path)[0] or "image/png"
    encoded = base64.b64encode(response.content).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def submit(
    prompt: str,
    image_urls: list[str],
    duration: int,
    resolution: str,
    ratio: str,
) -> str:
    headers = _headers()
    prompt = prompt.strip()
    if not prompt:
        raise ProviderError("MiniMax H3 提示词为空，请填写提示词或连接文本节点")
    if len(prompt) > 7000:
        raise ProviderError("MiniMax H3 提示词不能超过 7000 字符")
    if len(image_urls) > 2:
        raise ProviderError("MiniMax H3 首尾帧模式最多支持 2 张参考图")
    if not 4 <= duration <= 15:
        raise ProviderError("MiniMax H3 时长必须为 4~15 秒的整数")
    if resolution not in {"768P", "2K"}:
        raise ProviderError("MiniMax H3 分辨率仅支持 768P 或 2K")
    if ratio not in _ALLOWED_RATIOS:
        raise ProviderError("MiniMax H3 画面比例不支持")

    content: list[dict] = [{"type": "text", "text": prompt}]
    roles = ["first_frame", "last_frame"]
    for index, url in enumerate(image_urls):
        content.append(
            {
                "type": "image_url",
                "image_url": {"url": _image_url(url)},
                "role": roles[index],
            }
        )

    payload = {
        "model": config.MINIMAX_VIDEO_MODEL,
        "content": content,
        "resolution": resolution,
        "duration": duration,
    }
    # 图生视频比例由首帧决定；文生视频必须显式传比例。
    if not image_urls:
        payload["ratio"] = ratio

    try:
        response = requests.post(
            f"{config.MINIMAX_BASE_URL}/v2/video_generation",
            headers=headers,
            json=payload,
            timeout=60,
        )
    except requests.RequestException as exc:
        raise ProviderError(f"MiniMax H3 任务创建失败: {exc}") from exc
    data = _json(response)
    if response.status_code != 200:
        raise ProviderError(
            f"MiniMax H3 任务创建失败({response.status_code}): {_error_message(data)}"
        )
    task_id = data.get("task_id")
    if not task_id:
        raise ProviderError(f"MiniMax H3 创建响应缺少 task_id: {response.text[:300]}")
    return str(task_id)


def query(task_id: str) -> dict:
    try:
        response = requests.get(
            f"{config.MINIMAX_BASE_URL}/v2/query/video_generation/{task_id}",
            headers=_headers(),
            timeout=30,
        )
    except requests.RequestException as exc:
        raise ProviderError(f"MiniMax H3 任务查询失败: {exc}") from exc
    data = _json(response)
    if response.status_code != 200:
        raise ProviderError(
            f"MiniMax H3 任务查询失败({response.status_code}): {_error_message(data)}"
        )
    task = data.get("task")
    if not isinstance(task, dict) or not task.get("status"):
        raise ProviderError(f"MiniMax H3 查询响应缺少任务状态: {response.text[:300]}")
    return task


def task_error(task: dict) -> str:
    status = str(task.get("status") or "failed")
    return f"MiniMax H3 生成失败({status}): {_error_message(task)}"


def download(url: str, out_path: str) -> None:
    if not url:
        raise ProviderError("MiniMax H3 任务完成但缺少视频地址")
    try:
        with requests.get(url, stream=True, timeout=300) as response:
            response.raise_for_status()
            with open(out_path, "wb") as fh:
                for chunk in response.iter_content(chunk_size=1 << 16):
                    if chunk:
                        fh.write(chunk)
    except requests.RequestException as exc:
        raise ProviderError(f"MiniMax H3 视频下载失败: {exc}") from exc
