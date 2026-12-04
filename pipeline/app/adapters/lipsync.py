"""MuseTalk-MLX 唇同步适配器（heavy 组，常驻子进程，崩溃自愈）。

- 常驻进程用 conda `musetalk-mlx` 解释器拉起 `toolcli/lip/musetalk_runner.py`，
  模型权重首条任务时加载并常驻复用；协议为 stdin/stdout 逐行 JSON。
- 本适配器持有进程句柄：懒启动、串行执行、超时/崩溃后下次调用自动重启。
- 本期只做嘴部口型 + 轻微表情，头部保持静止；bbox 可空（交 runner 内部检测）。
- 备用引擎 FasterLivePortrait 本期不接入，失败由上层降级为静态底图 + 音频。
"""
from __future__ import annotations

import atexit
import json
import logging
import os
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

from ..common.errors import ModelError, ToolNotFound, ToolTimeout
from ..config import settings
from ..tools.runner import ToolGroup, ToolRunner

log = logging.getLogger(__name__)

RUNNER_SCRIPT = settings.pipeline_root / "toolcli" / "lip" / "musetalk_runner.py"
RUNNER_LOG = settings.media_root / "musetalk_runner.log"


@dataclass
class LipSyncResult:
    output: str
    frames: int = 0
    seconds: float = 0.0
    elapsed: float = 0.0
    loaded: bool = False


class _ResidentRunner:
    """常驻渲染进程句柄：懒启动、串行、崩溃自愈（对齐 digital-human musetalk_api._Runner）。"""

    def __init__(self) -> None:
        self.proc: subprocess.Popen | None = None
        self.lock = threading.Lock()
        self.model_loaded = False

    @property
    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def _spawn(self) -> None:
        RUNNER_LOG.parent.mkdir(parents=True, exist_ok=True)
        log_fh = open(RUNNER_LOG, "a")
        log_fh.write(f"\n=== 启动 MuseTalk 渲染进程 ===\n")
        log_fh.flush()
        self.proc = subprocess.Popen(
            [settings.musetalk_conda_python, str(RUNNER_SCRIPT),
             "--mlx-dir", settings.musetalk_weights_dir],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=log_fh,
            text=True,
            bufsize=1,
            cwd=str(RUNNER_SCRIPT.parent),
            start_new_session=True,
        )

    def call(self, req: dict, timeout: int) -> dict:
        with self.lock:
            if not self.running:
                self._spawn()
            proc = self.proc
            assert proc is not None
            try:
                proc.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
                proc.stdin.flush()
            except Exception as exc:  # noqa: BLE001
                self.kill()
                raise ModelError(f"渲染进程不可用: {exc}") from exc

            box: dict = {}

            def _read() -> None:
                try:
                    box["line"] = proc.stdout.readline()
                except Exception as exc:  # noqa: BLE001
                    box["error"] = str(exc)

            reader = threading.Thread(target=_read, daemon=True)
            reader.start()
            reader.join(timeout)
            if reader.is_alive():
                self.kill()
                raise ToolTimeout(f"唇同步渲染超时（>{timeout}s），已终止渲染进程")
            line = (box.get("line") or "").strip()
            if not line:
                self.kill()
                raise ModelError("渲染进程已退出（MLX 崩溃或权重缺失），下次调用自动重启")
            try:
                data = json.loads(line)
            except ValueError as exc:
                raise ModelError(f"渲染进程返回异常: {line[:200]}") from exc
            self.model_loaded = bool(data.get("loaded", self.model_loaded))
            return data

    def kill(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            try:
                self.proc.stdin.write(json.dumps({"cmd": "exit"}) + "\n")
                self.proc.stdin.flush()
                self.proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                try:
                    self.proc.kill()
                except Exception:  # noqa: BLE001
                    pass
        self.proc = None


# 模块级单例：跨 Activity / 跨镜头复用同一份常驻权重
_resident = _ResidentRunner()
atexit.register(_resident.kill)


class LipSyncAdapter:
    def __init__(self) -> None:
        self.runner = ToolRunner()

    def health(self) -> bool:
        return _resident.running

    def detect_faces(
        self,
        image_path: str,
        overlay_path: str,
        crop_path: str,
    ) -> dict:
        """静态图人脸检测：返回 {faces:[{bbox}], bbox, width, height}；写出框线叠加图与裁脸预览。

        供人工卡点环节使用；只加载 DWPose，不构建唇同步 pipe。
        """
        if not Path(image_path).exists():
            raise ModelError(f"待检测图像不存在: {image_path}")
        Path(overlay_path).parent.mkdir(parents=True, exist_ok=True)
        Path(crop_path).parent.mkdir(parents=True, exist_ok=True)
        req = {
            "cmd": "detect",
            "image": image_path,
            "overlay": overlay_path,
            "crop": crop_path,
            "mlx_dir": settings.musetalk_weights_dir,
        }
        self.runner.acquire_group(ToolGroup.HEAVY)
        try:
            data = _resident.call(req, timeout=settings.lipsync_timeout)
        finally:
            self.runner.release_group(ToolGroup.HEAVY)
        if not data.get("ok"):
            raise ModelError(f"人脸检测失败: {data.get('error') or '未知错误'}")
        return data

    def crop_face(self, image_path: str, crop_path: str, bbox: list[int]) -> dict:
        """按人工确认框裁脸预览（在 conda 子进程内完成，主 venv 无 cv2）。"""
        if not Path(image_path).exists():
            raise ModelError(f"源图不存在: {image_path}")
        Path(crop_path).parent.mkdir(parents=True, exist_ok=True)
        req = {"cmd": "crop", "image": image_path, "crop": crop_path, "bbox": bbox}
        self.runner.acquire_group(ToolGroup.HEAVY)
        try:
            data = _resident.call(req, timeout=settings.lipsync_timeout)
        finally:
            self.runner.release_group(ToolGroup.HEAVY)
        if not data.get("ok"):
            raise ModelError(f"裁脸失败: {data.get('error') or '未知错误'}")
        return data

    def lipsync(
        self,
        video_path: str,
        audio_path: str,
        out_path: str,
        *,
        bbox: list[int] | None = None,
        fps: int = 0,
    ) -> LipSyncResult:
        if not RUNNER_SCRIPT.exists():
            raise ToolNotFound(f"唇同步脚本不存在: {RUNNER_SCRIPT}")
        if not Path(video_path).exists():
            raise ModelError(f"底片视频不存在: {video_path}")
        if not Path(audio_path).exists():
            raise ModelError(f"配音音频不存在: {audio_path}")
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)

        req = {
            "cmd": "render",
            "video": video_path,
            "audio": audio_path,
            "out": out_path,
            "fps": int(fps or 0),
            "mlx_dir": settings.musetalk_weights_dir,
            "bbox": bbox,
        }

        self.runner.acquire_group(ToolGroup.HEAVY)
        try:
            data = _resident.call(req, timeout=settings.lipsync_timeout)
        finally:
            self.runner.release_group(ToolGroup.HEAVY)

        if not data.get("ok"):
            raise ModelError(f"唇同步失败: {data.get('error') or '未知错误'}")

        return LipSyncResult(
            output=data.get("output") or out_path,
            frames=int(data.get("frames") or 0),
            seconds=float(data.get("seconds") or 0.0),
            elapsed=float(data.get("elapsed") or 0.0),
            loaded=bool(data.get("loaded")),
        )
