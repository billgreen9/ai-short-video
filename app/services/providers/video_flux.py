"""视频生成（flux 引擎）：本地 FLUX.2 klein 生成目标帧 + ffmpeg 过渡合成"""
import contextlib
import logging
import os
import subprocess
import time

import requests

from ... import config
from . import ProviderError, normalize_flux_size, video_ffmpeg

log = logging.getLogger(__name__)


def _alive() -> bool:
    try:
        resp = requests.get(f"{config.FLUX_API_BASE}/health", timeout=2)
        return resp.status_code == 200
    except requests.RequestException:
        return False


def ensure_service() -> None:
    """服务未启动时按本机约定拉起（见 ~/tools/Flux2Klein/run.sh）。"""
    if _alive():
        return
    if not config.FLUX_AUTO_START:
        raise ProviderError(f"Flux 服务未启动（{config.FLUX_API_BASE}），请先执行 run.sh")

    script = os.path.join(config.FLUX_SERVICE_HOME, "run.sh")
    if not os.path.exists(script):
        raise ProviderError(f"Flux 服务未启动且找不到启动脚本: {script}")

    log.info("Flux 服务未就绪，自动拉起: %s", script)
    log_path = os.path.join(config.TMP_DIR, "flux.log")
    with open(log_path, "ab") as log_fh:
        subprocess.Popen(
            ["/bin/bash", script],
            cwd=config.FLUX_SERVICE_HOME,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )

    deadline = time.time() + config.FLUX_START_WAIT
    while time.time() < deadline:
        if _alive():
            log.info("Flux 服务已就绪")
            return
        time.sleep(3)
    raise ProviderError(f"Flux 服务启动超时（{config.FLUX_START_WAIT}s），详见 {log_path}")


def generate_frame(
    prompt: str,
    size: str,
    source_paths: str | list[str] | None,
    out_path: str,
) -> str:
    """用 FLUX 生成目标帧：有参考图走编辑接口（支持多张），否则走文生图。"""
    if isinstance(source_paths, (str, os.PathLike)):
        source_paths = [os.fspath(source_paths)]
    try:
        if source_paths:
            with contextlib.ExitStack() as stack:
                files = [
                    (
                        "image",
                        (
                            os.path.basename(path),
                            stack.enter_context(open(path, "rb")),
                            "image/png",
                        ),
                    )
                    for path in source_paths
                ]
                response = requests.post(
                    f"{config.FLUX_API_BASE}/v1/images/edits",
                    data={"prompt": prompt, "size": size, "steps": 4},
                    files=files,
                    timeout=config.FLUX_API_TIMEOUT,
                )
        else:
            response = requests.post(
                f"{config.FLUX_API_BASE}/v1/images/generations",
                json={"prompt": prompt, "size": size, "steps": 4},
                timeout=config.FLUX_API_TIMEOUT,
            )
    except requests.RequestException as exc:
        raise ProviderError(f"Flux 服务请求失败: {exc}") from exc

    if response.status_code != 200:
        raise ProviderError(
            f"Flux 服务返回 {response.status_code}: {response.text[:300]}"
        )

    with open(out_path, "wb") as fh:
        fh.write(response.content)
    return out_path


def generate(
    prompt: str,
    source_path: str | None,
    out_path: str,
    size: str | None,
    duration: float,
    fps: int,
    work_dir: str,
) -> str:
    ensure_service()
    frame_size = normalize_flux_size(size or "768x1344", maximum=2048)
    target_path = os.path.join(work_dir, "flux_target.png")
    generate_frame(prompt, frame_size, source_path, target_path)

    if source_path:
        video_ffmpeg.morph(
            source_path, target_path, out_path, duration=duration, fps=fps, size=size
        )
    else:
        video_ffmpeg.generate(
            image_path=target_path,
            out_path=out_path,
            motion="zoom_in",
            duration=duration,
            fps=fps,
            size=size,
        )
    return out_path
