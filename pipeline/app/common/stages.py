"""v5 阶段闸门词表：阶段顺序、中文标签与运行态取值（唯一来源）。

阶段只由「人工确认推进」向前移动；生成任务在阶段内排队执行，
worker 不会自己跨阶段推进，避免自动流水线绕过人工审核。
"""
from __future__ import annotations

STAGE_ORDER: list[str] = [
    "DRAFT",         # 已录入原文，尚未拆分
    "SCRIPT",        # 分镜/角色/场景表待确认
    "ASSETS",        # 角色图 + 场景图待确认
    "COMPOSITION",   # 镜头融合图待确认（一图一人）
    "TALKING",       # 胸像圈定 + 动漫开口说话视频待确认
    "MATERIALS",     # 每镜头成片就绪，供剪映手动剪辑
    "DONE",          # 已导出素材包
]

STAGE_LABELS: dict[str, str] = {
    "DRAFT": "录入原文",
    "SCRIPT": "分镜确认",
    "ASSETS": "角色/场景图",
    "COMPOSITION": "融合图确认",
    "TALKING": "口型视频确认",
    "MATERIALS": "素材交付",
    "DONE": "已完成",
}

# 运行态：与阶段正交，只描述「机器在不在干活」
STATUS_DRAFT = "DRAFT"
STATUS_QUEUED = "QUEUED"
STATUS_RUNNING = "RUNNING"
STATUS_WAITING = "WAITING_REVIEW"    # 阶段产物已就绪，等人工
STATUS_READY = "READY"               # 闸门已满足，等推进
STATUS_COMPLETED = "COMPLETED"
STATUS_FAILED = "FAILED"
STATUS_CANCELED = "CANCELED"
TERMINAL_STATUSES = frozenset({STATUS_COMPLETED, STATUS_FAILED, STATUS_CANCELED})

# 任务队列分组：同组同一时刻只跑一个 job（本机模型互斥 + 内存受限）
GROUP_TEXT = "text"      # 方舟 LLM（云端，不占本机内存）
GROUP_IMAGE = "image"    # 本机 flux / qwen-image，全局互斥
GROUP_AUDIO = "audio"    # video-cutter TTS 代理（云端）
GROUP_VIDEO = "video"    # ffmpeg 裁剪 / 合成
JOB_GROUPS = (GROUP_TEXT, GROUP_IMAGE, GROUP_AUDIO, GROUP_VIDEO)

# job.kind → 执行入口见 app.worker.DISPATCH
JOB_KINDS = (
    "EXPAND", "SPLIT", "CHARACTER", "SCENE", "CHARACTER_ONE", "SCENE_ONE",
    "COMPOSITION", "COMPOSITION_ONE", "AUDIO", "AUDIO_ONE", "BUST", "CLIP", "EXPORT",
)


def next_stage(stage: str) -> str | None:
    try:
        idx = STAGE_ORDER.index(stage)
    except ValueError:
        return None
    return STAGE_ORDER[idx + 1] if idx + 1 < len(STAGE_ORDER) else None


def prev_stage(stage: str) -> str | None:
    try:
        idx = STAGE_ORDER.index(stage)
    except ValueError:
        return None
    return STAGE_ORDER[idx - 1] if idx > 0 else None


def stage_label(stage: str) -> str:
    return STAGE_LABELS.get(stage, stage)
