"""Temporal Activity：每一步一个无状态活动，入参出参只传 ID / 小对象。

活动为同步函数，由 Worker 的 ThreadPoolExecutor 包装；每个活动自行开启 DB 会话。
"""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session
from temporalio import activity

from ..db.base import SessionLocal
from ..db.models import Story
from ..domain import asset_service, audio_service, lip_service, render_service, story_service

log = logging.getLogger(__name__)


def _session() -> Session:
    return SessionLocal()


@activity.defn(name="expand_story")
def expand_story_activity(story_id: int) -> dict[str, Any]:
    session = _session()
    try:
        result = story_service.expand_story(session, story_id)
        return {
            "story_id": story_id,
            "title": result.title,
            "degraded": result.degraded,
            "content_chars": len(result.content),
        }
    finally:
        session.close()


@activity.defn(name="split_script")
def split_script_activity(story_id: int) -> dict[str, Any]:
    session = _session()
    try:
        result = story_service.split_script(session, story_id)
        return {
            "story_id": story_id,
            "characters": len(result.characters),
            "scenes": len(result.scenes),
            "shots": len(result.shots),
        }
    finally:
        session.close()


@activity.defn(name="generate_character_assets")
def generate_character_assets_activity(story_id: int) -> dict[str, Any]:
    session = _session()
    try:
        summary = asset_service.generate_character_assets(session, story_id)
        return {"story_id": story_id, "characters": summary}
    finally:
        session.close()


@activity.defn(name="generate_scene_assets")
def generate_scene_assets_activity(story_id: int) -> dict[str, Any]:
    session = _session()
    try:
        summary = asset_service.generate_scene_assets(session, story_id)
        return {"story_id": story_id, "scenes": summary}
    finally:
        session.close()


@activity.defn(name="generate_composition_assets")
def generate_composition_assets_activity(story_id: int) -> dict[str, Any]:
    session = _session()
    try:
        summary = asset_service.generate_composition_assets(session, story_id)
        return {"story_id": story_id, "compositions": summary}
    finally:
        session.close()


@activity.defn(name="synthesize_story_audio")
def synthesize_story_audio_activity(story_id: int) -> dict[str, Any]:
    session = _session()
    try:
        summary = audio_service.synthesize_story_audio(session, story_id)
        return {"story_id": story_id, "audio": summary}
    finally:
        session.close()


@activity.defn(name="generate_shot_lipsync")
def generate_shot_lipsync_activity(story_id: int) -> dict[str, Any]:
    session = _session()
    try:
        summary = lip_service.generate_shot_lipsync(session, story_id)
        return {"story_id": story_id, "lipsync": summary}
    finally:
        session.close()


@activity.defn(name="render_final")
def render_final_activity(story_id: int) -> dict[str, Any]:
    session = _session()
    try:
        result = render_service.render_story(session, story_id)
        return {"story_id": story_id, "render": result}
    finally:
        session.close()


@activity.defn(name="mark_story_failed")
def mark_story_failed_activity(story_id: int, reason: str) -> None:
    session = _session()
    try:
        story = session.get(Story, story_id)
        # 终态（完成 / 失败 / 取消）不被失败兜底覆盖。
        if story and story.status not in ("COMPLETED", "FAILED", "CANCELED"):
            story.status = "FAILED"
            story.error = reason[:1000]
            session.commit()
    finally:
        session.close()
