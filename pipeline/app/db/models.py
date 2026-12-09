"""pl_* 业务表模型（SQLAlchemy 2.0）。

元数据入库；媒体文件只存 file_path / url。所有表含 created_at / updated_at。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base


class Story(Base):
    __tablename__ = "pl_story"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(Text, default="")
    raw_text: Mapped[str] = mapped_column(Text)
    # 运行态：DRAFT / QUEUED / RUNNING / WAITING_REVIEW / READY / COMPLETED / FAILED / CANCELED
    status: Mapped[str] = mapped_column(String(32), default="DRAFT", index=True)
    # v5 阶段闸门（推进只由人工确认触发）：
    # DRAFT → SCRIPT → ASSETS → CANVAS → MATERIALS → DONE
    stage: Mapped[str] = mapped_column(String(32), default="DRAFT", index=True)
    # 唯一尺寸旋钮：反推角色图 / 场景图 / 成片尺寸（见 config.derive_sizes）
    video_target: Mapped[str] = mapped_column(String(16), default="360x640")
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    workflow_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    final_video_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())

    script: Mapped[Script | None] = relationship(back_populates="story", uselist=False)
    characters: Mapped[list[Character]] = relationship(back_populates="story")
    scenes: Mapped[list[Scene]] = relationship(back_populates="story")
    shots: Mapped[list[Shot]] = relationship(back_populates="story")


class Script(Base):
    __tablename__ = "pl_script"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    story_id: Mapped[int] = mapped_column(ForeignKey("pl_story.id"), index=True)
    content: Mapped[str] = mapped_column(Text, default="")
    outline: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())

    story: Mapped[Story] = relationship(back_populates="script")


class Character(Base):
    __tablename__ = "pl_character"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    story_id: Mapped[int] = mapped_column(ForeignKey("pl_story.id"), index=True)
    char_id: Mapped[str] = mapped_column(String(32), index=True)
    name: Mapped[str] = mapped_column(Text, default="")
    age: Mapped[str] = mapped_column(Text, default="")
    appearance: Mapped[str] = mapped_column(Text, default="")
    face: Mapped[str] = mapped_column(Text, default="")
    hairstyle: Mapped[str] = mapped_column(Text, default="")
    outfit: Mapped[str] = mapped_column(Text, default="")
    body: Mapped[str] = mapped_column(Text, default="")
    traits: Mapped[str] = mapped_column(Text, default="")
    personality: Mapped[str] = mapped_column(Text, default="")
    speaking_style: Mapped[str] = mapped_column(Text, default="")
    voice: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    portrait_prompt: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # PENDING / READY / REVIEW_FAILED
    status: Mapped[str] = mapped_column(String(32), default="PENDING", index=True)
    current_asset_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())

    story: Mapped[Story] = relationship(back_populates="characters")


class Scene(Base):
    __tablename__ = "pl_scene"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    story_id: Mapped[int] = mapped_column(ForeignKey("pl_story.id"), index=True)
    scene_id: Mapped[str] = mapped_column(String(32), index=True)
    name: Mapped[str] = mapped_column(Text, default="")
    structure: Mapped[str] = mapped_column(Text, default="")
    objects: Mapped[str] = mapped_column(Text, default="")
    lighting: Mapped[str] = mapped_column(Text, default="")
    color: Mapped[str] = mapped_column(Text, default="")
    activity_area: Mapped[str] = mapped_column(Text, default="")
    background_prompt: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(32), default="PENDING", index=True)
    current_asset_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())

    story: Mapped[Story] = relationship(back_populates="scenes")


class Shot(Base):
    __tablename__ = "pl_shot"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    story_id: Mapped[int] = mapped_column(ForeignKey("pl_story.id"), index=True)
    shot_id: Mapped[str] = mapped_column(String(32), index=True)
    sequence: Mapped[int] = mapped_column(Integer, default=0)
    # SPEAKING / ACTION / REACTION
    shot_type: Mapped[str] = mapped_column(String(32), default="ACTION")
    scene_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    characters: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    speaker_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    dialogue: Mapped[str] = mapped_column(Text, default="")
    action: Mapped[str] = mapped_column(Text, default="")
    expression: Mapped[str] = mapped_column(Text, default="")
    emotion: Mapped[str] = mapped_column(Text, default="")
    visual_description: Mapped[str] = mapped_column(Text, default="")
    background_description: Mapped[str] = mapped_column(Text, default="")
    composition: Mapped[str] = mapped_column(Text, default="")
    estimated_duration: Mapped[float | None] = mapped_column(nullable=True)
    audio_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    audio_duration_sec: Mapped[float | None] = mapped_column(nullable=True)
    duration_sec: Mapped[float | None] = mapped_column(nullable=True)
    camera_motion: Mapped[str] = mapped_column(Text, default="")
    # 合并分镜组：同组镜头共用一张融合图（多句台词反复开口）；空串=未合并，每镜各自出图
    group_tag: Mapped[str] = mapped_column(String(32), default="")
    # 分镜生成（v5.7）：放弃制作 / 参考图显式列表 / 提示词模式；主图复用 current_asset_id
    # abandoned 镜头不参与配音、说话视频与成片
    abandoned: Mapped[bool] = mapped_column(default=False)
    # {"customized": bool, "items": [{"asset_id", "kind": character|scene|shot, "label"}]}
    # 未自定义时动态默认 = 角色定妆图 + 场景空镜图（取当前采用版本）
    reference_refs: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # 提示词弹窗最近保存的模式：single=单图 / fusion=多图融合
    prompt_mode: Mapped[str] = mapped_column(String(16), default="single")
    # 融合图提示词三层：{meta(元提示词), zh(中文), en(实际生图)}，人工可逐层改
    image_prompt: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # 人工选的生成尺寸（WxH，16 的倍数）；空串=用全局 comp_size
    gen_size: Mapped[str] = mapped_column(String(16), default="")
    need_multi_image: Mapped[bool] = mapped_column(default=False)
    needs_lipsync: Mapped[bool] = mapped_column(default=False)
    # 历史遗留列（v5.4 起裁剪下沉数字人，不再读写，保留只为兼容旧数据）
    bust_box: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    head_box: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    mouth_box: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    talk_task_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    # 当前采用的分镜视频（CLIP asset）；空=取最新版本（兼容存量）
    clip_asset_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    # PENDING / READY / REVIEW_FAILED / FAILED
    status: Mapped[str] = mapped_column(String(32), default="PENDING", index=True)
    current_asset_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())

    story: Mapped[Story] = relationship(back_populates="shots")


class Asset(Base):
    __tablename__ = "pl_asset"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    story_id: Mapped[int] = mapped_column(ForeignKey("pl_story.id"), index=True)
    # CHARACTER / SCENE / NODE / CLIP / AUDIO / FINAL
    asset_type: Mapped[str] = mapped_column(String(32), index=True)
    ref_type: Mapped[str] = mapped_column(String(32), index=True)
    ref_id: Mapped[str] = mapped_column(String(32), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    file_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    repair_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    model_params: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    source_asset_ids: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    # CANDIDATE / REVIEWING / APPROVED / REVIEW_FAILED / REJECTED
    review_status: Mapped[str] = mapped_column(String(32), default="CANDIDATE", index=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Review(Base):
    __tablename__ = "pl_review"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("pl_asset.id"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    passed: Mapped[bool] = mapped_column(default=False)
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    issues: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    repair_suggestion: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    reviewer_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    raw_response: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Job(Base):
    """pl_job：v5 串行队列（取代 Temporal 的调度层）。

    group 决定并发宽度：同组同一时刻只跑一个（本机模型互斥、内存受限），
    不同组可并行；priority 越小越先出队，人工「重新生成」用 0 插队。
    """
    __tablename__ = "pl_job"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    story_id: Mapped[int] = mapped_column(ForeignKey("pl_story.id"), index=True)
    # image / audio / clip —— 与本机模型互斥分组一致
    group: Mapped[str] = mapped_column(String(16), default="image", index=True)
    # EXPAND / SPLIT / CHARACTER / SCENE / COMPOSITION / AUDIO / BUST / CLIP
    kind: Mapped[str] = mapped_column(String(32), index=True)
    ref_type: Mapped[str] = mapped_column(String(32), default="")
    ref_id: Mapped[str] = mapped_column(String(32), default="")
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # QUEUED / RUNNING / DONE / FAILED / CANCELED
    status: Mapped[str] = mapped_column(String(16), default="QUEUED", index=True)
    priority: Mapped[int] = mapped_column(Integer, default=100)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=2)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class TalkTask(Base):
    """pl_talk_task：单个说话镜头的口型任务（数字人侧裁剪/渲染/回贴全自动）。

    pipeline 只负责把「原图 + 配音 + 目标尺寸」推给数字人，拿回整帧成片；
    胸像裁剪、嘴形动画、视频回贴都在数字人系统内完成（裁剪需人工确认后直出）。
    """
    __tablename__ = "pl_talk_task"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    story_id: Mapped[int] = mapped_column(ForeignKey("pl_story.id"), index=True)
    shot_id: Mapped[int] = mapped_column(ForeignKey("pl_shot.id"), index=True)
    # 对外任务号，用户在数字人页面按此 ID 确认裁剪
    task_no: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    # PENDING(等裁剪确认) / RENDERING / DONE / FAILED / SKIPPED
    status: Mapped[str] = mapped_column(String(16), default="PENDING", index=True)
    # 原图（整帧）：数字人侧自行裁剪胸像，不再由 pipeline 裁
    image_asset_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    image_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    image_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    audio_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    audio_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    spec: Mapped[str] = mapped_column(String(16), default="")
    crop_box: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # 数字人侧：口型素材包 key、任务 ID、回传的整帧成片
    viseme_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dh_task_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    video_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    video_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_sec: Mapped[float | None] = mapped_column(nullable=True)
    callback_token: Mapped[str] = mapped_column(String(64), default="")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    claimed_at: Mapped[datetime | None] = mapped_column(nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class CanvasNode(Base):
    """pl_canvas_node：画布节点（分镜组图片 / 开口说话视频）。

    图片节点按分镜组 1:1（node_key=grp:分镜N 或 shot:镜头主键）；
    视频节点按说话镜头 1:1（node_key=talk:镜头主键），状态由最新口型任务镜像。
    """
    __tablename__ = "pl_canvas_node"
    __table_args__ = (UniqueConstraint("story_id", "node_key", name="uq_pl_canvas_node_key"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    story_id: Mapped[int] = mapped_column(ForeignKey("pl_story.id"), index=True)
    node_key: Mapped[str] = mapped_column(String(64))
    # IMAGE / VIDEO
    kind: Mapped[str] = mapped_column(String(8), default="IMAGE", index=True)
    group_tag: Mapped[str] = mapped_column(String(32), default="")
    # 图片节点：组内代表镜头；视频节点：对应说话镜头
    shot_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    prompt: Mapped[str] = mapped_column(Text, default="")
    # 中文提示词（人工编辑源）；prompt 为原画布保存时自动翻译出的英文
    prompt_zh: Mapped[str | None] = mapped_column(Text, nullable=True)
    # PENDING / PROMPT_QUEUED / QUEUED / RUNNING / READY / FAILED
    status: Mapped[str] = mapped_column(String(24), default="PENDING", index=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    x: Mapped[int] = mapped_column(Integer, default=0)
    y: Mapped[int] = mapped_column(Integer, default=0)
    current_asset_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class CanvasEdge(Base):
    """pl_canvas_edge：图片节点间的视觉参考依赖（下游生成时注入上游已采用的图）。"""
    __tablename__ = "pl_canvas_edge"
    __table_args__ = (UniqueConstraint("source_id", "target_id", name="uq_pl_canvas_edge_pair"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    story_id: Mapped[int] = mapped_column(ForeignKey("pl_story.id"), index=True)
    source_id: Mapped[int] = mapped_column(BigInteger, index=True)
    target_id: Mapped[int] = mapped_column(BigInteger, index=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

