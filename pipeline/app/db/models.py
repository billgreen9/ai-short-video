"""pl_* 业务表模型（SQLAlchemy 2.0）。

元数据入库；媒体文件只存 file_path / url。所有表含 created_at / updated_at。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, ForeignKey, Integer, String, Text, func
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
    # DRAFT → SCRIPT → CHARACTER → SCENE → COMPOSITION → TALKING → MATERIALS → DONE
    stage: Mapped[str] = mapped_column(String(32), default="DRAFT", index=True)
    # 唯一尺寸旋钮：反推角色图 / 场景图 / 融合图 / 胸像 / 成片尺寸（见 config.derive_sizes）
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
    need_multi_image: Mapped[bool] = mapped_column(default=False)
    needs_lipsync: Mapped[bool] = mapped_column(default=False)
    # 胸像圈定（融合图原生像素，{x,y,w,h}）与其上的头部框 / 嘴部框（胸像自身像素）
    bust_box: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    head_box: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    mouth_box: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    talk_task_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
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
    # CHARACTER / SCENE / COMPOSITION / BUST / TALKING / CLIP / AUDIO / FINAL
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
    """pl_talk_task：动漫口型的「素材包」，供 digital-human 任务页人工交接。

    pipeline 只负责出包（胸像图 + 16k 音频 + 头部框 / 嘴部框）并在
    /api/pipeline/talk-tasks/{task_no} 暴露；口型图由用户在数字人页面录入，
    生成完成后由数字人页面带 task_no 回调写回视频。
    """
    __tablename__ = "pl_talk_task"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    story_id: Mapped[int] = mapped_column(ForeignKey("pl_story.id"), index=True)
    shot_id: Mapped[int] = mapped_column(ForeignKey("pl_shot.id"), index=True)
    # 对外任务号，用户在数字人页面按此 ID 录入素材
    task_no: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    # PENDING / CLAIMED / RENDERING / DONE / FAILED / SKIPPED
    status: Mapped[str] = mapped_column(String(16), default="PENDING", index=True)
    bust_asset_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    audio_asset_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    bust_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    bust_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    audio_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    audio_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    bust_size: Mapped[str] = mapped_column(String(16), default="")
    head_box: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    mouth_box: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # 数字人侧：口型素材包 key、任务 ID、回传视频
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

