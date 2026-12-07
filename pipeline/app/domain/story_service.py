"""故事 / 剧本 / 拆分镜领域服务：LLM 调用 + 结构化校验 + 落库。

Activity 层每次调用自行开启 DB 会话；本服务只接收 session 做业务读写。
"""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import delete
from sqlalchemy.orm import Session

from ..adapters.llm import LlmAdapter
from ..common.errors import InvalidOutput, NotFound
from ..config import parse_size, settings
from ..db.models import Character, Scene, Script, Shot, Story
from ..prompts.story import (
    EXPAND_SYSTEM,
    EXPAND_USER_TEMPLATE,
    SPLIT_SYSTEM,
    SPLIT_USER_TEMPLATE,
)
from ..schemas import ExpandStoryResult, SplitScriptResult

log = logging.getLogger(__name__)


def _normalize_target(value: str) -> str:
    """把 360×640 / 360:640 / 360 640 统一成 `360x640`。"""
    text = str(value).strip().lower().replace(" ", "")
    for sep in ("×", "*", "/", ":", "："):
        text = text.replace(sep, "x")
    return text


def create_story(
    session: Session,
    raw_text: str,
    title: str = "",
    config: dict | None = None,
    video_target: str | None = None,
) -> Story:
    target = _normalize_target(video_target or settings.video_target)
    parse_size(target)  # 尺寸写坏会让整条链路反推出非法宽高，录入时就拦
    story = Story(
        raw_text=raw_text,
        title=title or "",
        config=config or {},
        status="DRAFT",
        stage="DRAFT",
        video_target=target,
    )
    session.add(story)
    session.commit()
    session.refresh(story)
    return story


def get_story(session: Session, story_id: int) -> Story:
    story = session.get(Story, story_id)
    if story is None:
        raise InvalidOutput(f"故事不存在: {story_id}")
    return story


def expand_story(session: Session, story_id: int, llm: LlmAdapter | None = None) -> ExpandStoryResult:
    """故事扩写：调方舟 LLM，落 pl_script；失败按降级透传原文。"""
    story = get_story(session, story_id)
    llm = llm or LlmAdapter()

    try:
        data = llm.chat_json(
            EXPAND_SYSTEM,
            EXPAND_USER_TEMPLATE.format(raw_text=story.raw_text),
        )
        result = ExpandStoryResult.model_validate(data)
        degraded = False
    except Exception as exc:  # noqa: BLE001  降级：原文透传
        log.warning("扩写失败，降级透传原文: %s", exc)
        result = ExpandStoryResult(content=story.raw_text, degraded=True)
        degraded = True

    story.title = result.title or story.title or story.raw_text[:20]
    story.status = "PRODUCING"

    script = story.script
    if script is None:
        script = Script(story_id=story.id)
        session.add(script)
    script.content = result.content
    script.outline = {
        "title": result.title,
        "genre": result.genre,
        "global_style": result.global_style,
        "degraded": degraded,
    }
    script.model = settings.ark_model
    script.params = {"degraded": degraded}
    session.commit()
    return result


def split_script(session: Session, story_id: int, llm: LlmAdapter | None = None) -> SplitScriptResult:
    """拆分镜 + 角色 + 场景，校验后落库；重修一次仍失败抛 InvalidOutput。"""
    story = get_story(session, story_id)
    if story.script is None:
        raise InvalidOutput("剧本尚未生成，无法拆分镜")
    llm = llm or LlmAdapter()

    data = llm.chat_json(
        SPLIT_SYSTEM,
        SPLIT_USER_TEMPLATE.format(script_content=story.script.content),
    )
    try:
        result = SplitScriptResult.model_validate(data)
    except Exception as exc:
        # 重修一次
        log.warning("拆分镜 JSON 校验失败，重修一次: %s", exc)
        data = llm.chat_json(
            SPLIT_SYSTEM,
            SPLIT_USER_TEMPLATE.format(script_content=story.script.content),
        )
        result = SplitScriptResult.model_validate(data)

    if not result.shots:
        raise InvalidOutput("拆分镜结果为空")

    _persist_split(session, story, result)
    story.status = "SCRIPT_READY"
    session.commit()
    return result


def _persist_split(session: Session, story: Story, result: SplitScriptResult) -> None:
    # 清掉旧的拆分结果（Phase 1 尚无资产绑定；资产版本在 Phase 2 后保留）
    session.execute(delete(Character).where(Character.story_id == story.id))
    session.execute(delete(Scene).where(Scene.story_id == story.id))
    session.execute(delete(Shot).where(Shot.story_id == story.id))

    for spec in result.characters:
        session.add(Character(
            story_id=story.id,
            char_id=spec.char_id,
            name=spec.name,
            age=spec.age,
            appearance=spec.appearance,
            face=spec.face,
            hairstyle=spec.hairstyle,
            outfit=spec.outfit,
            body=spec.body,
            traits=spec.traits,
            personality=spec.personality,
            speaking_style=spec.speaking_style,
            voice=spec.voice.model_dump(),
            portrait_prompt=spec.portrait_prompt,
        ))

    for spec in result.scenes:
        session.add(Scene(
            story_id=story.id,
            scene_id=spec.scene_id,
            name=spec.name,
            structure=spec.structure,
            objects=spec.objects,
            lighting=spec.lighting,
            color=spec.color,
            activity_area=spec.activity_area,
            background_prompt=spec.background_prompt,
        ))

    for spec in result.shots:
        needs_lipsync = bool(spec.dialogue.strip()) if spec.shot_type == "SPEAKING" else spec.needs_lipsync
        session.add(Shot(
            story_id=story.id,
            shot_id=spec.shot_id,
            sequence=spec.sequence,
            shot_type=spec.shot_type,
            scene_id=spec.scene_id,
            characters=spec.characters,
            speaker_id=spec.speaker_id,
            dialogue=spec.dialogue,
            action=spec.action,
            expression=spec.expression,
            emotion=spec.emotion,
            visual_description=spec.visual_description,
            background_description=spec.background_description,
            composition=spec.composition,
            estimated_duration=spec.estimated_duration,
            needs_lipsync=needs_lipsync,
        ))

    if story.script:
        story.script.outline.update({
            "title": result.title,
            "genre": result.genre,
            "global_style": result.global_style,
        })


def update_story_text(
    session: Session, story_id: int, raw_text: str | None = None, title: str | None = None
) -> Story:
    """人工订正故事原文/标题：改完需要重新扩写拆分，所以只允许在拆分前改。"""
    story = get_story(session, story_id)
    changed: list[str] = []
    if raw_text is not None and raw_text.strip() and raw_text != story.raw_text:
        story.raw_text = raw_text.strip()
        changed.append("raw_text")
    if title is not None and title.strip() and title.strip() != story.title:
        story.title = title.strip()
        changed.append("title")
    if changed:
        session.commit()
        session.refresh(story)
        log.info("人工订正故事#%s 字段=%s", story_id, ",".join(changed))
    return story


def get_script(session: Session, story_id: int) -> Script | None:
    return get_story(session, story_id).script


# ---------- 人工订正（拆分结果不可能全对，改字段比重跑 LLM 快且省） ----------

EDITABLE: dict[str, tuple[str, ...]] = {
    "character": (
        "name", "age", "appearance", "face", "hairstyle", "outfit", "body",
        "traits", "personality", "speaking_style", "voice",
    ),
    "scene": ("name", "structure", "objects", "lighting", "color", "activity_area"),
    "shot": (
        "sequence", "shot_type", "scene_id", "characters", "speaker_id", "dialogue",
        "action", "expression", "emotion", "visual_description", "background_description",
        "composition", "camera_motion",
    ),
}

_MODELS = {"character": Character, "scene": Scene, "shot": Shot}


def update_record(session: Session, kind: str, pk: int, patch: dict[str, Any]) -> Any:
    """按白名单改字段：None 表示「不改」，空串表示「清空」。"""
    if kind not in _MODELS:
        raise InvalidOutput(f"不支持编辑的对象类型: {kind}")
    obj = session.get(_MODELS[kind], pk)
    if obj is None:
        raise NotFound(f"{kind} 不存在: {pk}")
    allowed = set(EDITABLE[kind])
    changed: list[str] = []
    for key, value in (patch or {}).items():
        if value is None or key not in allowed:
            continue
        if isinstance(value, str):
            value = value.strip()
        if getattr(obj, key) != value:
            setattr(obj, key, value)
            changed.append(key)
    if kind == "shot" and changed:
        # 台词决定这个镜头要不要做口型，人工改完必须同步
        obj.needs_lipsync = bool((obj.dialogue or "").strip())
    if changed:
        session.commit()
        session.refresh(obj)
        log.info("人工订正 %s#%s 字段=%s", kind, pk, ",".join(changed))
    return obj
