"""流水线 HTTP 路由。

- 提交故事（启动 Temporal 工作流）、查询状态；
- 资产只读查询 + 手动重生成（D13 开发页数据源）。
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..db.base import get_session
from ..db.models import Asset, Character, Review, Scene, Shot, Story
from ..domain import asset_service, audio_service, lip_service, render_service, story_service
from ..schemas import CreateStoryRequest, StoryDTO
from ..workflow.starter import (
    cancel_production_workflow,
    fetch_workflow_progress,
    start_production_workflow,
)

router = APIRouter(prefix="/api/pipeline", tags=["pipeline"])
log = logging.getLogger(__name__)


class RegenerateRequest(BaseModel):
    note: str | None = None


class ReviewRequest(BaseModel):
    passed: bool
    note: str | None = None


class FaceBoxRequest(BaseModel):
    bbox: list[int]


class FaceSelectRequest(BaseModel):
    index: int


# ---------- 资产序列化 ----------

def _review_dto(session: Session, asset: Asset) -> dict[str, Any] | None:
    review: Review | None = asset_service.latest_review(session, asset.id)
    if review is None:
        return None
    return {
        "passed": review.passed,
        "score": review.score,
        "issues": review.issues,
        "repair_suggestion": review.repair_suggestion,
        "reviewer_model": review.reviewer_model,
        "created_at": review.created_at.isoformat() if review.created_at else None,
    }


def _asset_dto(session: Session, asset: Asset | None) -> dict[str, Any] | None:
    if asset is None:
        return None
    return {
        "id": asset.id,
        "version": asset.version,
        "url": asset_service.asset_image_url(asset),
        "review_status": asset.review_status,
        "prompt": asset.prompt,
        "repair_prompt": asset.repair_prompt,
        "model_name": asset.model_name,
        "review": _review_dto(session, asset),
    }


def _versions_dto(session: Session, story_id: int, asset_type: str, ref_type: str, ref_id: str) -> list[dict]:
    assets = asset_service.list_versions(session, story_id, asset_type, ref_type, ref_id)
    return [_asset_dto(session, a) for a in assets]


def _current_asset(session: Session, asset_id: int | None) -> Asset | None:
    if asset_id is None:
        return None
    return session.get(Asset, asset_id)


def _char_dto(session: Session, c: Character) -> dict[str, Any]:
    return {
        "id": c.id,
        "char_id": c.char_id,
        "name": c.name,
        "status": c.status,
        "appearance": c.appearance,
        "hairstyle": c.hairstyle,
        "outfit": c.outfit,
        "current_asset": _asset_dto(session, _current_asset(session, c.current_asset_id)),
        "versions": _versions_dto(session, c.story_id, "CHARACTER", "character", c.char_id),
    }


def _scene_dto(session: Session, s: Scene) -> dict[str, Any]:
    return {
        "id": s.id,
        "scene_id": s.scene_id,
        "name": s.name,
        "status": s.status,
        "current_asset": _asset_dto(session, _current_asset(session, s.current_asset_id)),
        "versions": _versions_dto(session, s.story_id, "SCENE", "scene", s.scene_id),
    }


def _latest_version(session: Session, story_id: int, asset_type: str, ref_id: str) -> Asset | None:
    versions = asset_service.list_versions(session, story_id, asset_type, "shot", ref_id)
    return versions[-1] if versions else None


def _shot_dto(session: Session, s: Shot) -> dict[str, Any]:
    audio_versions = asset_service.list_versions(session, s.story_id, "AUDIO", "shot", s.shot_id)
    audio_asset = audio_versions[-1] if audio_versions else None
    matte_asset = _latest_version(session, s.story_id, "MATTE", s.shot_id)
    facebox_asset = _latest_version(session, s.story_id, "FACEBOX", s.shot_id)
    facecrop_asset = _latest_version(session, s.story_id, "FACECROP", s.shot_id)
    talk_asset = _latest_version(session, s.story_id, "TALKING", s.shot_id)
    clip_asset = _latest_version(session, s.story_id, "CLIP", s.shot_id)
    talk_params = (talk_asset.model_params or {}) if talk_asset else {}
    facebox_params = (facebox_asset.model_params or {}) if facebox_asset else {}
    return {
        "id": s.id,
        "shot_id": s.shot_id,
        "sequence": s.sequence,
        "shot_type": s.shot_type,
        "scene_id": s.scene_id,
        "speaker_id": s.speaker_id,
        "dialogue": s.dialogue,
        "action": s.action,
        "expression": s.expression,
        "emotion": s.emotion,
        "status": s.status,
        "current_asset": _asset_dto(session, _current_asset(session, s.current_asset_id)),
        "versions": _versions_dto(session, s.story_id, "COMPOSITION", "shot", s.shot_id),
        "audio_url": s.audio_url,
        "audio_duration_sec": s.audio_duration_sec,
        "duration_sec": s.duration_sec,
        "camera_motion": s.camera_motion,
        "need_multi_image": s.need_multi_image,
        "needs_lipsync": s.needs_lipsync,
        "audio_asset": _asset_dto(session, audio_asset),
        "matte_asset": _asset_dto(session, matte_asset),
        "facebox_asset": _asset_dto(session, facebox_asset),
        "facecrop_asset": _asset_dto(session, facecrop_asset),
        "talk_asset": _asset_dto(session, talk_asset),
        "clip_asset": _asset_dto(session, clip_asset),
        "talk_fallback": bool(talk_params.get("fallback")),
        "talk_bbox": talk_params.get("bbox"),
        "facebox_bbox": facebox_params.get("bbox"),
        "facebox_edited": bool(facebox_params.get("edited")),
        "facebox_faces": facebox_params.get("faces") or [],
        "facebox_selected": facebox_params.get("selected", 0),
    }


# ---------- 故事 / 任务 ----------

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


@router.post("/stories/{story_id}/cancel")
async def cancel_story(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    story = session.get(Story, story_id)
    if story is None:
        raise HTTPException(status_code=404, detail="故事不存在")
    cancelled = await cancel_production_workflow(story_id)
    if story.status not in ("COMPLETED", "FAILED", "CANCELED"):
        story.status = "CANCELED"
        session.commit()
    return {"story_id": story_id, "cancelled": cancelled, "status": story.status}


@router.get("/stories/{story_id}/progress")
async def story_progress(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    story = session.get(Story, story_id)
    if story is None:
        raise HTTPException(status_code=404, detail="故事不存在")
    workflow = await fetch_workflow_progress(story_id)
    return {
        "story_id": story_id,
        "status": story.status,
        "error": story.error,
        "workflow": workflow,
    }


@router.get("/tasks")
def list_tasks(session: Session = Depends(get_session)) -> dict[str, Any]:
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
    story = session.get(Story, story_id)
    if story is None:
        raise HTTPException(status_code=404, detail="故事不存在")

    final_asset = (
        session.query(Asset)
        .filter(
            Asset.story_id == story.id,
            Asset.asset_type == "FINAL",
            Asset.ref_type == "story",
            Asset.ref_id == str(story.id),
        )
        .order_by(Asset.version.desc())
        .first()
    )

    return {
        "story": StoryDTO.model_validate(story).model_dump(),
        "final": _asset_dto(session, final_asset),
        "final_video_url": story.final_video_url,
        "characters": [_char_dto(session, c) for c in story.characters],
        "scenes": [_scene_dto(session, s) for s in story.scenes],
        "shots": [_shot_dto(session, s) for s in sorted(story.shots, key=lambda x: x.sequence)],
    }


# ---------- 角色 / 场景 资产 ----------

@router.get("/stories/{story_id}/characters")
def list_characters(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    story = session.get(Story, story_id)
    if story is None:
        raise HTTPException(status_code=404, detail="故事不存在")
    return {"characters": [_char_dto(session, c) for c in story.characters]}


@router.get("/stories/{story_id}/scenes")
def list_scenes(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    story = session.get(Story, story_id)
    if story is None:
        raise HTTPException(status_code=404, detail="故事不存在")
    return {"scenes": [_scene_dto(session, s) for s in story.scenes]}


@router.get("/stories/{story_id}/shots")
def list_shots(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    story = session.get(Story, story_id)
    if story is None:
        raise HTTPException(status_code=404, detail="故事不存在")
    shots = sorted(story.shots, key=lambda x: x.sequence)
    return {"shots": [_shot_dto(session, s) for s in shots]}


@router.post("/characters/{character_id}/regenerate")
def regenerate_character(
    character_id: int, req: RegenerateRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    outcome = asset_service.regenerate_character(session, character_id, req.note)
    char = session.get(Character, character_id)
    return {"status": outcome.status, "attempts": outcome.attempts, "character": _char_dto(session, char)}


@router.post("/scenes/{scene_id}/regenerate")
def regenerate_scene(
    scene_id: int, req: RegenerateRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    outcome = asset_service.regenerate_scene(session, scene_id, req.note)
    scene = session.get(Scene, scene_id)
    return {"status": outcome.status, "attempts": outcome.attempts, "scene": _scene_dto(session, scene)}


@router.post("/shots/{shot_id}/regenerate")
def regenerate_shot(
    shot_id: int, req: RegenerateRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    outcome = asset_service.regenerate_shot(session, shot_id, req.note)
    shot = session.get(Shot, shot_id)
    return {"status": outcome.status, "attempts": outcome.attempts, "shot": _shot_dto(session, shot)}


@router.post("/stories/{story_id}/audio")
def synthesize_story_audio(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    summary = audio_service.synthesize_story_audio(session, story_id)
    story = session.get(Story, story_id)
    return {"story_id": story_id, "audio": summary, "status": story.status if story else None}


@router.post("/shots/{shot_id}/audio/regenerate")
def regenerate_shot_audio(shot_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    outcome = audio_service.regenerate_shot_audio(session, shot_id)
    shot = session.get(Shot, shot_id)
    return {"outcome": outcome, "shot": _shot_dto(session, shot)}


@router.post("/stories/{story_id}/lipsync")
def generate_story_lipsync(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    summary = lip_service.generate_shot_lipsync(session, story_id)
    story = session.get(Story, story_id)
    return {"story_id": story_id, "lipsync": summary, "status": story.status if story else None}


@router.post("/shots/{shot_id}/lipsync/regenerate")
def regenerate_shot_lipsync(shot_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    outcome = lip_service.regenerate_shot_lipsync(session, shot_id)
    shot = session.get(Shot, shot_id)
    return {"outcome": outcome, "shot": _shot_dto(session, shot)}


# ---------- 人工卡点：抠图 / 人脸框 / 裁脸 / 人工触发生成 ----------

@router.post("/shots/{shot_id}/matting/run")
def run_shot_matting(shot_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    outcome = lip_service.run_shot_matting(session, shot_id)
    shot = session.get(Shot, shot_id)
    return {"outcome": outcome, "shot": _shot_dto(session, shot)}


@router.post("/shots/{shot_id}/faces/detect")
def run_shot_face_detect(shot_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    outcome = lip_service.run_shot_face_detect(session, shot_id)
    shot = session.get(Shot, shot_id)
    return {"outcome": outcome, "shot": _shot_dto(session, shot)}


@router.put("/shots/{shot_id}/facebox")
def edit_shot_face_box(
    shot_id: int, req: FaceBoxRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    outcome = lip_service.edit_shot_face_box(session, shot_id, req.bbox)
    shot = session.get(Shot, shot_id)
    return {"outcome": outcome, "shot": _shot_dto(session, shot)}


@router.post("/shots/{shot_id}/facebox/select")
def select_shot_face(
    shot_id: int, req: FaceSelectRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    outcome = lip_service.select_shot_face(session, shot_id, req.index)
    shot = session.get(Shot, shot_id)
    return {"outcome": outcome, "shot": _shot_dto(session, shot)}


@router.post("/shots/{shot_id}/lipsync/run")
def run_shot_lipsync(shot_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    outcome = lip_service.run_shot_lipsync(session, shot_id)
    shot = session.get(Shot, shot_id)
    return {"outcome": outcome, "shot": _shot_dto(session, shot)}


@router.post("/assets/{asset_id}/review")
def review_asset(
    asset_id: int, req: ReviewRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    asset = asset_service.apply_human_review(session, asset_id, req.passed, req.note)
    session.commit()
    return {"asset_id": asset.id, "review_status": asset.review_status}


@router.post("/stories/{story_id}/render")
def render_story(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    result = render_service.render_story(session, story_id)
    story = session.get(Story, story_id)
    return {"story_id": story_id, "render": result, "status": story.status if story else None}
