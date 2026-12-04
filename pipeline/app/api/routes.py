"""流水线 HTTP 路由。

Phase 1：提交故事（启动 Temporal 工作流）、查询状态。
资产浏览 / 手动重生成接口在 Phase 2/3 接入（见设计文档 §6.6）。
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db.base import get_session
from ..db.models import Character, Scene, Shot, Story
from ..domain import story_service
from ..schemas import CreateStoryRequest, StoryDTO
from ..workflow.starter import start_production_workflow

router = APIRouter(prefix="/api/pipeline", tags=["pipeline"])
log = logging.getLogger(__name__)


@router.post("/stories", response_model=StoryDTO)
async def create_story(req: CreateStoryRequest, session: Session = Depends(get_session)) -> StoryDTO:
    if not req.raw_text.strip():
        raise HTTPException(status_code=400, detail="故事文本不能为空")
    story = story_service.create_story(session, req.raw_text, req.title, req.config)
    try:
        workflow_id = await start_production_workflow(story.id)
        story.workflow_id = workflow_id
        story.status = "PRODUCING"
        session.commit()
        session.refresh(story)
    except Exception as exc:  # noqa: BLE001
        story.status = "FAILED"
        story.error = str(exc)[:1000]
        session.commit()
        log.exception("启动工作流失败 story_id=%s", story.id)
        raise HTTPException(status_code=502, detail=f"工作流启动失败: {exc}") from exc
    return StoryDTO.model_validate(story)


@router.get("/stories/{story_id}", response_model=StoryDTO)
def get_story(story_id: int, session: Session = Depends(get_session)) -> StoryDTO:
    story = session.get(Story, story_id)
    if story is None:
        raise HTTPException(status_code=404, detail="故事不存在")
    return StoryDTO.model_validate(story)


@router.get("/tasks")
def list_tasks(session: Session = Depends(get_session)) -> dict[str, Any]:
    """任务列表（D13 开发页数据源，Phase 1 先返回基础状态）。"""
    stories = session.query(Story).order_by(Story.id.desc()).limit(100).all()
    return {
        "tasks": [
            {
                "id": s.id,
                "title": s.title,
                "status": s.status,
                "workflow_id": s.workflow_id,
                "final_video_url": s.final_video_url,
                "error": s.error,
            }
            for s in stories
        ]
    }


@router.get("/stories/{story_id}/overview")
def story_overview(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    """角色 / 场景 / 镜头概览（开发页数据源；Phase 2 起补充资产图与审核状态）。"""
    story = session.get(Story, story_id)
    if story is None:
        raise HTTPException(status_code=404, detail="故事不存在")

    def _char(c: Character) -> dict[str, Any]:
        return {
            "id": c.id,
            "char_id": c.char_id,
            "name": c.name,
            "status": c.status,
            "current_asset_id": c.current_asset_id,
            "appearance": c.appearance,
            "hairstyle": c.hairstyle,
            "outfit": c.outfit,
        }

    def _scene(s: Scene) -> dict[str, Any]:
        return {
            "id": s.id,
            "scene_id": s.scene_id,
            "name": s.name,
            "status": s.status,
            "current_asset_id": s.current_asset_id,
        }

    def _shot(s: Shot) -> dict[str, Any]:
        return {
            "id": s.id,
            "shot_id": s.shot_id,
            "sequence": s.sequence,
            "shot_type": s.shot_type,
            "scene_id": s.scene_id,
            "speaker_id": s.speaker_id,
            "dialogue": s.dialogue,
            "status": s.status,
            "current_asset_id": s.current_asset_id,
            "needs_lipsync": s.needs_lipsync,
            "duration_sec": s.duration_sec,
        }

    return {
        "story": StoryDTO.model_validate(story).model_dump(),
        "characters": [_char(c) for c in story.characters],
        "scenes": [_scene(s) for s in story.scenes],
        "shots": [_shot(s) for s in sorted(story.shots, key=lambda x: x.sequence)],
    }
