#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rembg 抠图子进程脚本（由 rembg venv 解释器运行，主工程 venv 不装 onnxruntime）。

输入一张融合图，输出：
- 人物 RGBA 图（前景带透明通道）
- 前景 alpha mask（L 模式）
- 人物包围盒 bbox=[x1,y1,x2,y2]（alpha 非零区域，像素坐标，左上角原点）

结果以一行 JSON 打到 stdout；失败打印 {"ok": false, "error": ...} 并以非零退出。
模型权重目录通过环境变量 U2NET_HOME 指向 ~/tools/rembg（其下 models/<name>/*.onnx）。
"""
import argparse
import json
import sys
from pathlib import Path

from PIL import Image

from rembg import new_session, remove


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out-person", required=True)
    ap.add_argument("--out-mask", required=True)
    ap.add_argument("--model", default="birefnet-general")
    a = ap.parse_args()

    try:
        session = new_session(a.model)
        inp = Image.open(a.input).convert("RGBA")
        out = remove(inp, session=session).convert("RGBA")

        Path(a.out_person).parent.mkdir(parents=True, exist_ok=True)
        out.save(a.out_person)

        alpha = out.split()[-1]
        alpha.save(a.out_mask)

        bbox = alpha.getbbox()
        w, h = out.size
        print(json.dumps({
            "ok": True,
            "person": a.out_person,
            "mask": a.out_mask,
            "bbox": list(bbox) if bbox else None,
            "width": w,
            "height": h,
        }, ensure_ascii=False))
        return 0
    except Exception as exc:  # noqa: BLE001  子进程边界统一兜底
        print(json.dumps({"ok": False, "error": str(exc)[:500]}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main())
