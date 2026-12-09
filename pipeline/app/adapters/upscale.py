"""Real-ESRGAN 超分适配器：等比 4x 放大分镜图，返回 PNG 字节与输出宽高。

- 本地 ncnn-vulkan 二进制（Metal），单张秒级，不走 HTTP 服务；
- 模型默认 remacri-4x（Upscayl 同款），缺失时回退 realesrgan-x4plus-anime；
- 与生图同属 image 组互斥，acquire/release 由 domain 层负责；
- 尺寸解析直接读 PNG IHDR，不依赖 PIL。
"""
from __future__ import annotations

import logging
import struct
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ..common.errors import ModelError, ToolNotFound
from ..config import settings
from ..tools.runner import ToolGroup, ToolRunner, ToolSpec

log = logging.getLogger(__name__)

SCALES = (2, 3, 4)  # ncnn 二进制支持任意整数倍，业务只开放 2–4
DEFAULT_MODEL = "remacri-4x"
FALLBACK_MODEL = "realesrgan-x4plus-anime"

runner = ToolRunner()


@dataclass
class UpscaleResult:
    data: bytes
    width: int
    height: int
    model: str
    elapsed: float


def png_size(data: bytes) -> tuple[int, int] | None:
    """读 PNG IHDR 的宽高；非 PNG 返回 None。"""
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        width, height = struct.unpack(">II", data[16:24])
        return width, height
    return None


def png_file_size(path: str) -> tuple[int, int] | None:
    try:
        with open(path, "rb") as fh:
            return png_size(fh.read(24))
    except OSError:
        return None


class UpscaleAdapter:
    def __init__(self) -> None:
        self.home = Path(settings.upscale_home)
        self.bin = self.home / "realesrgan-ncnn-vulkan"
        self.models = self.home / "models"
        self.timeout = settings.upscale_timeout

    def _pick_model(self) -> str:
        for name in (DEFAULT_MODEL, FALLBACK_MODEL):
            if (self.models / f"{name}.param").exists() and (self.models / f"{name}.bin").exists():
                return name
        raise ToolNotFound(f"超分模型缺失（{self.models} 下没有 {DEFAULT_MODEL} / {FALLBACK_MODEL}）")

    def upscale(self, src_path: str, scale: int = 4) -> UpscaleResult:
        if scale not in SCALES:
            raise ModelError(f"超分比例只支持 {SCALES} 整数倍: {scale}")
        if not self.bin.exists():
            raise ToolNotFound(f"超分工具未安装: {self.bin}")
        if not Path(src_path).exists():
            raise ModelError(f"源图不存在: {src_path}")
        model = self._pick_model()

        with tempfile.TemporaryDirectory(prefix="upscale_") as tmp:
            out = Path(tmp) / "out.png"
            spec = ToolSpec(name="realesrgan-ncnn-vulkan", group=ToolGroup.IMAGE, timeout=self.timeout)
            result = runner.run(
                spec,
                [
                    str(self.bin),
                    "-i", src_path,
                    "-o", str(out),
                    "-m", str(self.models),
                    "-n", model,
                    "-s", str(scale),
                    "-f", "png",
                ],
                timeout=self.timeout,
            )
            if not out.exists():
                raise ModelError(f"超分未产出文件：{(result.get('stdout') or '')[:200]}")
            data = out.read_bytes()

        dims = png_size(data)
        if dims is None:
            raise ModelError("超分输出不是有效 PNG")
        log.info("超分完成 %s -> %sx%s (model=%s, x%s, %ss)", src_path, dims[0], dims[1], model, scale, result["elapsed"])
        return UpscaleResult(data=data, width=dims[0], height=dims[1], model=model, elapsed=result["elapsed"])
