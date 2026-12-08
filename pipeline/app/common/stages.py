"""v5 阶段闸门词表：阶段顺序、中文标签与运行态取值（唯一来源）。

阶段只由「人工确认推进」向前移动；生成任务在阶段内排队执行，
worker 不会自己跨阶段推进，避免自动流水线绕过人工审核。
"""
from __future__ import annotations

STAGE_ORDER: list[str] = [
    "DRAFT",         # 已录入原文，尚未拆分
    "SCRIPT",        # 分镜/角色/场景表待确认
    "ROLES",         # 角色定妆图待确认
    "SCENES",        # 场景空镜图待确认
    "BOARDS",        # 分镜生成：主图 / 提示词 / 配音 / 说话视频（原融合图+素材交付合并）
    "DONE",          # 已确认完成（素材包在分镜生成页顶栏随时合成导出）
]

STAGE_LABELS: dict[str, str] = {
    "DRAFT": "录入原文",
    "SCRIPT": "分镜确认",
    "ROLES": "角色图",
    "SCENES": "场景图",
    "BOARDS": "分镜生成",
    # MATERIALS 已并入 BOARDS，仅留给旧数据/旧深链显示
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
GROUP_VIDEO = "video"    # ffmpeg / 数字人提交与回贴（串行）
JOB_GROUPS = (GROUP_TEXT, GROUP_IMAGE, GROUP_AUDIO, GROUP_VIDEO)

# job.kind → 执行入口见 app.worker.DISPATCH
JOB_KINDS = (
    "EXPAND", "SPLIT", "CHARACTER", "SCENE", "CHARACTER_ONE", "SCENE_ONE",
    "AUDIO", "AUDIO_ONE",
    "BOARD", "BOARD_ONE",
    # 画布阶段已下线，NODE_* 仅保留给历史任务
    "NODE_PROMPT", "NODE_PROMPT_ONE", "NODE_IMAGE", "TALK",
    "CLIP", "EXPORT",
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
