"""rembg 抠图适配器（light 组，子进程隔离在 rembg venv）。

- 输入融合图本地路径，输出人物 RGBA 图、alpha mask 与人物包围盒；
- 主模型 birefnet-general，本地 onnx 权重经 U2NET_HOME 指向 ~/tools/rembg；
- 主工程 venv 不装 onnxruntime，重活全部在子进程内完成。
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

from ..common.errors import ModelError
from ..config import settings
from ..tools.runner import ToolGroup, ToolRunner, ToolSpec

log = logging.getLogger(__name__)

MATTING_SCRIPT = settings.pipeline_root / "toolcli" / "matting" / "run_matting.py"


@dataclass
class MattingResult:
    person_path: str
    mask_path: str
    bbox: list[int] | None
    width: int
    height: int


class MattingAdapter:
    def __init__(self) -> None:
        self.runner = ToolRunner()
        self.spec = ToolSpec(
            name="rembg",
            group=ToolGroup.LIGHT,
            interpreter=settings.rembg_venv_python,
            workdir=str(settings.pipeline_root),
            env={"U2NET_HOME": str(Path(settings.rembg_model_dir).parent)},
            timeout=settings.matting_timeout,
        )

    def matting(self, image_path: str, out_person: str, out_mask: str) -> MattingResult:
        if not MATTING_SCRIPT.exists():
            raise ModelError(f"抠图脚本不存在: {MATTING_SCRIPT}")
        args = [
            str(MATTING_SCRIPT),
            "--input", image_path,
            "--out-person", out_person,
            "--out-mask", out_mask,
            "--model", settings.rembg_model,
        ]
        result = self.runner.run(self.spec, args, timeout=settings.matting_timeout)
        stdout = (result.get("stdout") or "").strip()
        try:
            data = json.loads(stdout.splitlines()[-1])
        except (ValueError, IndexError) as exc:
            raise ModelError(f"抠图返回解析失败: {stdout[:200]}") from exc
        if not data.get("ok"):
            raise ModelError(f"抠图失败: {data.get('error') or stdout[:200]}")

        return MattingResult(
            person_path=data["person"],
            mask_path=data["mask"],
            bbox=data.get("bbox"),
            width=int(data.get("width") or 0),
            height=int(data.get("height") or 0),
        )
