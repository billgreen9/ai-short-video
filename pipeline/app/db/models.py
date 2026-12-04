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
    # DRAFT / PRODUCING / SCRIPT_READY / ASSETS_READY / COMPOSITION_READY / AUDIO_READY / LIPSYNC_READY / REVIEW_FAILED / COMPLETED / FAILED / CANCELED
    status: Mapped[str] = mapped_column(String(32), default="DRAFT", index=True)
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
    # CHARACTER / SCENE / COMPOSITION / MATTE / TALKING / CLIP / AUDIO / FINAL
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
