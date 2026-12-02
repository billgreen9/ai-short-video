"""图片生成：调用本机 qwen-image2.1 代理（默认返回 PNG 流）"""
import logging
import os
import subprocess
import time

import requests

from ... import config
from . import ProviderError, snap_size

log = logging.getLogger(__name__)


def _alive() -> bool:
    try:
        requests.get(f"{config.IMAGE_API_BASE}/v1/models", timeout=2)
        return True
    except requests.RequestException:
        return False


def _ensure_service() -> None:
    """服务未启动时按本机约定拉起（见 ~/tools/qwen-image2.1/start.sh）。"""
    if _alive():
        return
    if not config.IMAGE_AUTO_START:
        raise ProviderError(f"图片服务未启动（{config.IMAGE_API_BASE}），请先执行 start.sh")

    script = os.path.join(config.IMAGE_SERVICE_HOME, "start.sh")
    if not os.path.exists(script):
        raise ProviderError(f"图片服务未启动且找不到启动脚本: {script}")

    log.info("图片服务未就绪，自动拉起: %s", script)
    log_path = os.path.join(config.TMP_DIR, "qwen-image.log")
    with open(log_path, "ab") as log_fh:
        subprocess.Popen(
            ["/bin/bash", script],
            cwd=config.IMAGE_SERVICE_HOME,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )

    deadline = time.time() + config.IMAGE_START_WAIT
    while time.time() < deadline:
        if _alive():
            log.info("图片服务已就绪")
            return
        time.sleep(3)
    raise ProviderError(f"图片服务启动超时（{config.IMAGE_START_WAIT}s），详见 {log_path}")


def generate(prompt: str, size: str, out_path: str, ref_path: str | None = None) -> str:
    """生成图片并落盘，返回本地路径。带 ref_path 时走指令改图（参考图 + 提示词）。"""
    _ensure_service()
    # 服务要求每边 256–2048 且为 16 的倍数，非标准尺寸自动对齐
    size = snap_size(size)

    try:
        if ref_path:
            with open(ref_path, "rb") as fh:
                response = requests.post(
                    f"{config.IMAGE_API_BASE}/v1/images/edits",
                    data={"prompt": prompt, "size": size},
                    files={"image": ("reference.png", fh, "image/png")},
                    timeout=config.IMAGE_API_TIMEOUT,
                )
        else:
            response = requests.post(
                f"{config.IMAGE_API_BASE}/v1/images/generations",
                json={"prompt": prompt, "size": size, "n": 1, "steps": config.IMAGE_STEPS},
                timeout=config.IMAGE_API_TIMEOUT,
            )
    except requests.RequestException as exc:
        raise ProviderError(f"图片服务请求失败: {exc}") from exc

    if response.status_code != 200:
        raise ProviderError(
            f"图片服务返回 {response.status_code}: {response.text[:300]}"
        )

    content_type = response.headers.get("content-type", "")
    if "image" not in content_type:
        raise ProviderError(f"图片服务返回了非图片内容: {content_type} {response.text[:200]}")

    with open(out_path, "wb") as fh:
        fh.write(response.content)
    return out_path
