"""ToolRunner：统一子进程 / HTTP 工具调用入口。

约束（设计文档 §8.2 / §9.4）：
- 业务代码禁止散落 `subprocess`，一律经本 Runner；
- 统一环境 / 工作目录 / 超时 / stdout-stderr / 进程树取消 / 错误分类；
- 服务类工具先 `health` 探活，未就绪按懒启动拉起；
- 分组互斥：`image` 与 `heavy` 互斥，同组串行；`light` 不强占大模型内存。

Phase 1 先落地：错误分类、子进程包装、分组常量与互斥钩子。
真实的自启动 / 互斥关停进程树在 Phase 2（生图）/ Phase 5（唇同步）接入对应工具时补齐。
"""
from __future__ import annotations

import enum
import logging
import os
import subprocess
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import requests

from ..common.errors import Cancelled, InvalidOutput, ModelError, ToolNotFound, ToolTimeout

log = logging.getLogger(__name__)


class ToolGroup(str, enum.Enum):
    IMAGE = "image"      # FLUX + qwen-image 生图 + qwen-vl 看图审核；同组串行，彼此不同时启动
    HEAVY = "heavy"      # MuseTalk / FLP 等重模型，与生图组互斥
    LIGHT = "light"      # rembg / ffmpeg / 云端 HTTP，自身限流


@dataclass
class ToolSpec:
    name: str
    group: ToolGroup
    workdir: str | None = None
    interpreter: str | None = None          # 指定解释器（conda env / venv python）
    env: dict[str, str] = field(default_factory=dict)
    health_url: str | None = None
    port: int | None = None
    start_script: str | None = None
    stop_script: str | None = None
    timeout: int = 300


class ToolRunner:
    """单例式 Runner；Adapter 持有 spec，通过 Runner 调用。"""

    def __init__(self) -> None:
        self._group_lock: dict[ToolGroup, threading.Lock] = {
            g: threading.Lock() for g in ToolGroup
        }

    # ---- 探活 ----
    def health(self, spec: ToolSpec) -> bool:
        if not spec.health_url:
            return False
        try:
            resp = requests.get(spec.health_url, timeout=3)
            return resp.status_code == 200
        except requests.RequestException:
            return False

    # ---- 互斥钩子 ----
    def acquire_group(self, group: ToolGroup) -> None:
        """占用分组锁（进程内串行）；跨进程进程树关停在接入真实重模型进程后补齐。"""
        self._group_lock[group].acquire()
        log.info("acquire group %s", group.value)

    def release_group(self, group: ToolGroup) -> None:
        try:
            self._group_lock[group].release()
        except RuntimeError:
            pass
        log.info("release group %s", group.value)

    # ---- 子进程包装 ----
    def run(
        self,
        spec: ToolSpec,
        args: list[str],
        *,
        input_json: dict[str, Any] | None = None,
        timeout: int | None = None,
        stdin_text: str | None = None,
    ) -> dict[str, Any]:
        """运行子进程，返回标准化结果；失败抛分类异常。"""
        cmd = [spec.interpreter, *args] if spec.interpreter else args
        if not cmd:
            raise ToolNotFound("空命令")

        deadline = timeout or spec.timeout
        started = time.time()
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=spec.workdir,
                env={**os.environ, **spec.env} if spec.env else None,
                stdin=subprocess.PIPE if (input_json is not None or stdin_text) else None,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                start_new_session=True,
            )
        except FileNotFoundError as exc:
            raise ToolNotFound(f"工具可执行文件不存在: {cmd[0]}") from exc

        try:
            payload = stdin_text
            if input_json is not None:
                import json as _json

                payload = _json.dumps(input_json, ensure_ascii=False)
            stdout, stderr = proc.communicate(input=payload, timeout=deadline)
        except subprocess.TimeoutExpired as exc:
            self._kill_tree(proc)
            raise ToolTimeout(f"工具超时（{deadline}s）: {spec.name}") from exc
        except KeyboardInterrupt as exc:
            self._kill_tree(proc)
            raise Cancelled("工具调用被取消") from exc

        elapsed = round(time.time() - started, 2)
        if proc.returncode != 0:
            raise ModelError(
                f"工具退出码 {proc.returncode}: {stderr[-300:]}",
                detail={"stderr": stderr[-500:], "elapsed": elapsed},
            )

        result: dict[str, Any] = {"ok": True, "elapsed": elapsed, "stdout": stdout.strip()}
        if stderr.strip():
            result["stderr"] = stderr.strip()[-1000:]
        return result

    @staticmethod
    def _kill_tree(proc: subprocess.Popen) -> None:
        try:
            proc.kill()
        except Exception:  # noqa: BLE001
            pass
