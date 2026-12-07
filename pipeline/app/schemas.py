"""Pydantic 契约：LLM 结构化输出 + API DTO。"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

ShotType = Literal["SPEAKING", "ACTION", "REACTION"]


def _coerce_prompt_dict(value: Any) -> dict[str, Any]:
    """LLM 偶尔把 prompt 字段返回成纯字符串，统一收敛为 dict（text 键）。"""
    if value is None:
        return {}
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        return {"text": value}
    return {"value": str(value)}


# ---------- LLM：故事扩写 ----------
class ExpandStoryResult(BaseModel):
    title: str = ""
    genre: str = ""
    global_style: str = "日式赛璐璐动漫"
    content: str = Field(description="剧本正文，含对白/语气/情绪/动作")
    degraded: bool = False


# ---------- LLM：拆分镜 / 角色 / 场景 ----------
class VoiceSpec(BaseModel):
    gender: str = ""
    pitch: str = ""
    speed: str = ""
    voice_id: str = ""


class CharacterSpec(BaseModel):
    char_id: str
    name: str = ""
    age: str = ""
    appearance: str = ""
    face: str = ""
    hairstyle: str = ""
    outfit: str = ""
    body: str = ""
    traits: str = ""
    personality: str = ""
    speaking_style: str = ""
    voice: VoiceSpec = Field(default_factory=VoiceSpec)
    portrait_prompt: dict[str, Any] = Field(default_factory=dict)

    @field_validator("portrait_prompt", mode="before")
    @classmethod
    def _v_portrait_prompt(cls, value: Any) -> dict[str, Any]:
        return _coerce_prompt_dict(value)


class SceneSpec(BaseModel):
    scene_id: str
    name: str = ""
    structure: str = ""
    objects: str = ""
    lighting: str = ""
    color: str = ""
    activity_area: str = ""
    background_prompt: dict[str, Any] = Field(default_factory=dict)

    @field_validator("background_prompt", mode="before")
    @classmethod
    def _v_background_prompt(cls, value: Any) -> dict[str, Any]:
        return _coerce_prompt_dict(value)


class ShotSpec(BaseModel):
    shot_id: str
    sequence: int = 0
    shot_type: ShotType = "ACTION"
    scene_id: str | None = None
    characters: list[str] = Field(default_factory=list)
    speaker_id: str | None = None
    dialogue: str = ""
    action: str = ""
    expression: str = ""
    emotion: str = ""
    visual_description: str = ""
    background_description: str = ""
    composition: str = ""
    camera_motion: str = ""
    estimated_duration: float | None = None
    needs_lipsync: bool = False


class SplitScriptResult(BaseModel):
    title: str = ""
    genre: str = ""
    global_style: str = "日式赛璐璐动漫"
    characters: list[CharacterSpec] = Field(default_factory=list)
    scenes: list[SceneSpec] = Field(default_factory=list)
    shots: list[ShotSpec] = Field(default_factory=list)


# ---------- API ----------
class CreateStoryRequest(BaseModel):
    raw_text: str
    title: str = ""
    # 唯一尺寸旋钮：留空取配置默认（VIDEO_TARGET）
    video_target: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)


class StoryDTO(BaseModel):
    id: int
    title: str
    status: str
    stage: str
    video_target: str
    workflow_id: str | None = None
    final_video_url: str | None = None
    error: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)

    model_config = {"from_attributes": True}
