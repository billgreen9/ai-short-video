"""生图适配器：FLUX.2 klein / qwen-image 2.1，统一返回 PNG 字节。

- 两者同属 image 组互斥（见 ToolRunner），互斥由调用方在 domain 层 acquire/release；
- 服务懒启动：先探活，未就绪抛 ToolNotFound（提示手动 run.sh），不自启进程树（Phase 2 先保守）；
- 响应统一为 image/png 二进制流，不走 base64 JSON。
"""
from __future__ import annotations

import contextlib
import logging
import os
import subprocess
import time

import requests

from ..common.errors import ModelError, ToolNotFound
from ..config import settings
from ..prompts.image import NEGATIVE_PROMPT

log = logging.getLogger(__name__)


class ImageAdapter:
    def __init__(self, provider: str | None = None) -> None:
        self.provider = (provider or settings.image_provider).lower()
        self.timeout = settings.image_timeout
        self.steps = settings.image_steps

    # ---- 探活 / 懒启动 ----
    def health(self) -> bool:
        if self.provider == "qwen":
            return self._alive(settings.qwen_image_base, "/v1/models")
        return self._alive(settings.flux_base, "/health")

    @staticmethod
    def _alive(base: str, path: str) -> bool:
        try:
            resp = requests.get(f"{base.rstrip('/')}{path}", timeout=3)
            return resp.status_code == 200
        except requests.RequestException:
            return False

    def _ensure_alive(self) -> None:
        if self.health():
            return
        self._start_service()

    def _start_service(self) -> None:
        if self.provider == "qwen":
            home, script = settings.qwen_image_home, "start.sh"
        else:
            home, script = settings.flux_home, "run.sh"
        script_path = os.path.join(home, script)
        if not os.path.exists(script_path):
            raise ToolNotFound(f"生图服务未就绪且找不到启动脚本: {script_path}")

        log.info("生图服务未就绪，懒启动: %s", script_path)
        log_path = str(settings.media_root / f"{self.provider}_service.log")
        # 不能继承主服务的 PORT：run.sh/start.sh 用 PORT 决定自己的端口并会杀掉占用者，
        # 透传会把主服务当冲突进程杀掉（合并单端口后踩过坑）
        env = {k: v for k, v in os.environ.items() if k != "PORT"}
        with open(log_path, "ab") as log_fh:
            subprocess.Popen(
                ["/bin/bash", script],
                cwd=home,
                env=env,
                stdout=log_fh,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )

        deadline = time.time() + settings.image_start_wait
        while time.time() < deadline:
            time.sleep(3)
            if self.health():
                log.info("生图服务已就绪: %s", self.provider)
                return
        raise ToolNotFound(f"生图服务启动超时（{settings.image_start_wait}s），详见 {log_path}")

    # ---- 文生图 ----
    def text_to_image(self, prompt: str, size: str, seed: int | None = None) -> bytes:
        self._ensure_alive()
        if self.provider == "qwen":
            return self._qwen_generations(prompt, size, seed)
        return self._flux_generations(prompt, size, seed)

    # ---- 图生图 / 多参考编辑（Phase 3 融合图使用）----
    def edit_image(
        self, prompt: str, ref_paths: list[str], size: str, seed: int | None = None
    ) -> bytes:
        self._ensure_alive()
        if not ref_paths:
            return self.text_to_image(prompt, size, seed)
        if self.provider == "qwen":
            # qwen-image 底层仅单张参考图
            return self._qwen_img2img(prompt, ref_paths[0], size, seed)
        return self._flux_edits(prompt, ref_paths, size, seed)

    # ---- FLUX ----
    def _flux_generations(self, prompt: str, size: str, seed: int | None) -> bytes:
        payload: dict = {"prompt": prompt, "size": size, "steps": self.steps}
        if seed is not None:
            payload["seed"] = seed
        resp = requests.post(
            f"{settings.flux_base.rstrip('/')}/v1/images/generations",
            json=payload,
            timeout=self.timeout,
        )
        return self._to_png(resp, "FLUX 文生图")

    def _flux_edits(self, prompt: str, ref_paths: list[str], size: str, seed: int | None) -> bytes:
        with contextlib.ExitStack() as stack:
            files = [
                (
                    "image",
                    (os.path.basename(p), stack.enter_context(open(p, "rb")), "image/png"),
                )
                for p in ref_paths
            ]
            data: dict = {"prompt": prompt, "size": size, "steps": self.steps}
            if seed is not None:
                data["seed"] = seed
            resp = requests.post(
                f"{settings.flux_base.rstrip('/')}/v1/images/edits",
                data=data,
                files=files,
                timeout=self.timeout,
            )
        return self._to_png(resp, "FLUX 编辑")

    # ---- qwen-image ----
    def _qwen_generations(self, prompt: str, size: str, seed: int | None) -> bytes:
        payload: dict = {
            "prompt": prompt,
            "size": size,
            "steps": self.steps,
            "negative_prompt": NEGATIVE_PROMPT,
        }
        if seed is not None:
            payload["seed"] = seed
        resp = requests.post(
            f"{settings.qwen_image_base.rstrip('/')}/v1/images/generations",
            json=payload,
            timeout=self.timeout,
        )
        return self._to_png(resp, "qwen 文生图")

    def _qwen_img2img(self, prompt: str, ref_path: str, size: str, seed: int | None) -> bytes:
        with open(ref_path, "rb") as fh:
            data: dict = {"prompt": prompt, "size": size, "negative_prompt": NEGATIVE_PROMPT}
            if seed is not None:
                data["seed"] = seed
            resp = requests.post(
                f"{settings.qwen_image_base.rstrip('/')}/v1/images/img2img",
                data=data,
                files={"image": (os.path.basename(ref_path), fh, "image/png")},
                timeout=self.timeout,
            )
        return self._to_png(resp, "qwen 图生图")

    @staticmethod
    def _to_png(resp: requests.Response, label: str) -> bytes:
        if resp.status_code >= 300:
            raise ModelError(f"{label} HTTP {resp.status_code}: {resp.text[:300]}")
        content = resp.content
        if not content or len(content) < 100:
            raise ModelError(f"{label} 返回内容为空或非图片")
        return content
