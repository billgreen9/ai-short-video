"""把「目标成片尺寸 → 各阶段尺寸」的档位表导出成 docs/sizes.md。

尺寸唯一入口是 `app.config.derive_sizes()`，所以这份文档只能由脚本生成，别手改
（改了下次跑就被覆盖）。改完 `pipeline/.env` 的 VIDEO_TARGET / CHAR_RATIO /
BUST_RATIO / IMAGE_MAX_SIDE 后重新跑一次即可。

用法（在 `pipeline/` 目录下）：
    ../.venv/bin/python scripts/export_sizes.py            # 写 ../docs/sizes.md
    ../.venv/bin/python scripts/export_sizes.py --stdout    # 只打印，不落盘
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

PIPELINE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PIPELINE_ROOT))

from app.config import (  # noqa: E402
    BUST_ASPECT,
    CHAR_ASPECT,
    CROP_ALIGN,
    IMAGE_ALIGN,
    derive_sizes,
    parse_size,
    settings,
)

# 工作台 ① 的下拉档位 + 后续可能升的档位；540x960 / 720x1280 只作对照，未开下拉
TIERS: list[tuple[str, str]] = [
    ("360x640", "竖屏 9:16 · 当前默认，本机 flux 最省时"),
    ("480x854", "竖屏 16:9 近似 · 工作台可切"),
    ("540x960", "竖屏 9:16 升配 · 需手动写 VIDEO_TARGET"),
    ("720x1280", "对照档 · 本机生图明显变慢，未实测"),
]
# 胸像比例对嘴部像素量的影响（唯一影响口型清晰度的旋钮）
BUST_RATIOS = [0.45, 0.6, 0.75]
DOC = PIPELINE_ROOT.parent / "docs" / "sizes.md"

STAGES = [
    ("fusion", "④ 融合图（角色+场景，单帧单人）", "生图，16 对齐"),
    ("scene", "③ 场景背景图", "生图，16 对齐"),
    ("character", "③ 角色定妆图", "生图，参考图，可按 CHAR_RATIO 降"),
    ("bust", "④ 胸像（从融合图裁出）", "裁剪，8 对齐，不增生图耗时"),
    ("talking", "⑤ 口型视频（digital-human 出片）", "= 胸像尺寸，回贴时只裁不补边"),
]


def px(size: str) -> int:
    w, h = parse_size(size)
    return w * h


def mouth_px(bust: str) -> tuple[int, int]:
    """经验估算：嘴部框约 胸像宽/6 × 胸像高/11（人工可框更大，这里只用来比较清晰度下限）。"""
    w, h = parse_size(bust)
    return round(w / 6), round(h / 11)


def tier_row(target: str, desc: str, live: bool) -> str:
    plan = derive_sizes(target, char_ratio=settings.char_ratio, bust_ratio=settings.bust_ratio,
                        max_side=settings.image_max_side)
    mw, mh = mouth_px(plan["bust"])
    name = f"**{target}**" if live else target
    mark = " ⬅ 当前" if live else ""
    return (
        f"| {name}{mark} | {desc} | {plan['fusion']} | {plan['scene']} | {plan['character']} | "
        f"{plan['bust']} | {mw}×{mh} | {plan['long_side']} | {plan['cost']['character']} |"
    )


def main() -> None:
    to_stdout = "--stdout" in sys.argv
    live = settings.video_target
    plan = settings.size_plan or derive_sizes(live, char_ratio=settings.char_ratio, bust_ratio=settings.bust_ratio)
    fusion_px = px(plan["fusion"])

    env_file = PIPELINE_ROOT / ".env"
    env_src = f"`{env_file.relative_to(PIPELINE_ROOT.parent)}`" if env_file.exists() else "代码默认值（**当前没有 `pipeline/.env`**）"
    lines: list[str] = [
        "# 档位尺寸表（自动生成，勿手改）",
        "",
        f"> 由 `pipeline/scripts/export_sizes.py` 从 `app.config.derive_sizes()` 导出 · "
        f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime())} · "
        f"当前生效 `VIDEO_TARGET={live}`",
        "",
        "重新生成：`cd ai-short-video/pipeline && ../.venv/bin/python scripts/export_sizes.py`",
        "",
        "## 唯一旋钮",
        "",
        f"只配目标成片尺寸 `VIDEO_TARGET={live}`，其余阶段全部反推。当前比例："
        f"`CHAR_RATIO={settings.char_ratio}`、`BUST_RATIO={settings.bust_ratio}`、"
        f"`IMAGE_MAX_SIDE={settings.image_max_side}`（0 = 不限）。",
        "",
        f"取值优先级：进程环境变量 > `pipeline/.env` > 代码默认；当前来源：{env_src}。",
        "",
        "反推规则（代码里的硬约束）：",
        "",
        f"- 融合图 / 场景图 = 目标尺寸**向上**取 {IMAGE_ALIGN} 倍数（只多裁不放大，成片再偶数对齐裁到目标）；",
        f"- 角色图长边 = `CHAR_RATIO` × 融合图长边，比例 {CHAR_ASPECT[0]}:{CHAR_ASPECT[1]}，向上取 {IMAGE_ALIGN} 倍数；",
        f"- 胸像 = 口型视频，长边 = `BUST_RATIO` × 融合图长边，比例 {BUST_ASPECT[0]}:{BUST_ASPECT[1]}，"
        f"向上取 {CROP_ALIGN} 倍数（从融合图裁出，不占生图耗时）；",
        "- 单位是像素；`cost` 是该阶段相对融合图的像素量，用来估本机 flux 串行耗时。",
        "",
        "## 当前生效档位",
        "",
        "| 阶段 | 尺寸 | 来源 | 像素量 | 相对融合图 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for key, label, origin in STAGES:
        size = plan[key]
        w, h = parse_size(size)
        ratio = px(size) / fusion_px
        lines.append(f"| {label} | `{size}` | {origin} | {w * h:,} | {ratio:.2f}× |")
    mw, mh = mouth_px(plan["bust"])
    lines += [
        f"| ⑤ 嘴部框（经验估算） | `{mw}×{mh}` | 胸像宽/6 × 高/11，人工框选可更大 | {mw * mh:,} | "
        f"{mw * mh / fusion_px:.3f}× |",
        "",
        f"目标成片 `{plan['video']}`，融合图长边 {plan['long_side']} px，"
        f"生图像素成本：角色 {plan['cost']['character']}× / 场景 {plan['cost']['scene']}× / 融合 {plan['cost']['fusion']}×。",
        "",
        "## 各档位对照（同一比例，换 `VIDEO_TARGET` 即切档）",
        "",
        "| 目标成片 | 说明 | 融合图 | 场景 | 角色定妆 | 胸像 = 口型 | 嘴框估算 | 融合长边 | 角色像素成本 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for target, desc in TIERS:
        lines.append(tier_row(target, desc, target == live))
    lines += [
        "",
        (f"本表已按当前 `IMAGE_MAX_SIDE={settings.image_max_side}` 收缩（收缩后成片会 upscale）。"
         if settings.image_max_side else "本表未设生图上限（`IMAGE_MAX_SIDE=0`），升档前先确认本机 flux 撑得住。"),
        "",
        "升档只需给 pipeline 进程换一个变量：`pipeline/.env` 里加一行 "
        "`VIDEO_TARGET=540x960`（或启动前 `export VIDEO_TARGET=540x960`），重启后工作台顶栏和 "
        "`/health` 的 `sizes` 会跟着变，本文档重跑一次即同步。",
        "",
        "## `BUST_RATIO` 对口型清晰度的影响",
        "",
        f"以当前 `{live}` 为例。胸像直接决定口型视频的嘴部像素量，是本机唯一值得调的画质旋钮"
        "（不影响生图耗时，只影响 digital-human 出片量）：",
        "",
        "| BUST_RATIO | 胸像 = 口型视频 | 嘴框估算 | 相对当前 |",
        "| --- | --- | --- | --- |",
    ]
    base = px(plan["bust"])
    for r in BUST_RATIOS:
        p = derive_sizes(live, char_ratio=settings.char_ratio, bust_ratio=r,
                         max_side=settings.image_max_side)
        w, h = parse_size(p["bust"])
        cw, ch = mouth_px(p["bust"])
        mark = " ⬅ 当前" if abs(r - settings.bust_ratio) < 1e-6 else ""
        lines.append(f"| {r}{mark} | `{p['bust']}` | {cw}×{ch} | {w * h / base:.2f}× |")

    dotenv_keys: set[str] = set()
    if env_file.exists():
        for ln in env_file.read_text(encoding="utf-8").splitlines():
            ln = ln.strip()
            if ln and not ln.startswith("#") and "=" in ln:
                dotenv_keys.add(ln.split("=", 1)[0].strip())

    def origin(name: str) -> str:
        keys = name.split(" / ")
        if any(os.environ.get(k) for k in keys):
            return "进程环境变量"
        if any(k in dotenv_keys for k in keys):
            return "`pipeline/.env`"
        return "未显式设置 → 反推/默认"

    env_rows = [
        ("VIDEO_TARGET", live, "目标成片尺寸，尺寸反推的唯一入口"),
        ("CHAR_RATIO", str(settings.char_ratio), "角色图长边 / 融合图长边；降到 0.5 明显省生图时间"),
        ("BUST_RATIO", str(settings.bust_ratio), "胸像（=口型视频）长边 / 融合图长边；决定嘴部像素量"),
        ("IMAGE_MAX_SIDE", str(settings.image_max_side), ">0 时给生图设硬上限，只收缩不放大（收缩后成片会 upscale）"),
        ("CHAR_SIZE", settings.char_size, "显式覆盖角色图尺寸（优先于反推）"),
        ("SCENE_SIZE", settings.scene_size, "显式覆盖场景图尺寸"),
        ("COMP_SIZE", settings.comp_size, "显式覆盖融合图尺寸；也是胸像框的坐标画布"),
        ("BUST_SIZE", settings.bust_size, "显式覆盖胸像尺寸；也是头/嘴框的坐标画布"),
        ("RENDER_WIDTH / RENDER_HEIGHT", f"{settings.render_width} / {settings.render_height}", "最终渲染尺寸，默认跟 VIDEO_TARGET"),
    ]
    lines += [
        "",
        "## 环境变量",
        "",
        "| 变量 | 当前值 | 来源 | 作用 |",
        "| --- | --- | --- | --- |",
    ]
    lines += [f"| `{k}` | `{v}` | {origin(k)} | {note} |" for k, v, note in env_rows]
    lines += [
        "",
        "「来源」按跑本脚本的 shell 环境判定；pipeline 进程若是别的环境启动的，"
        "以 `GET /health` 返回的 `video_target` / `sizes` 为准。",
    ]
    lines += [
        "",
        "## 框选坐标空间（容易踩的坑）",
        "",
        f"- `bust_box` 属于**融合图**像素空间（当前 `{settings.comp_size}`）；",
        f"- `head_box` / `mouth_box` 属于**胸像**像素空间（当前 `{settings.bust_size}`）；",
        "- 回贴时 pipeline 只做一次缩放裁切，两套坐标不可混用；",
        f"- 空框 = 取消圈定（不再夹成 {CROP_ALIGN}×{CROP_ALIGN}），头部区留空可由 digital-human 页按嘴框外扩。",
        "",
    ]

    text = "\n".join(lines)
    if to_stdout:
        print(text)
        return
    DOC.parent.mkdir(parents=True, exist_ok=True)
    DOC.write_text(text, encoding="utf-8")
    print(f"已写入 {DOC}（{len(text)} 字符，当前档位 {live}）")


if __name__ == "__main__":
    main()
