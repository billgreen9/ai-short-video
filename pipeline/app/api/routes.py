"""v5 API：阶段闸门 + 串行队列 + 画布 + 数字人口型任务交接。

两条硬约束：
- 生成动作一律只入队（人工触发的重生成 priority=0 插队），HTTP 不等模型；
- 阶段前进只由 `/advance` 触发；闸门不满足返回 blockers，`force=true` 可越过（提示不硬拦）。
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..common import stages
from ..common.errors import InvalidOutput, NotFound
from ..config import settings
from ..db.base import get_session
from ..db.models import Asset, CanvasEdge, CanvasNode, Character, Job, Review, Scene, Shot, Story, TalkTask
from ..domain import (
    asset_service,
    board_service,
    canvas_service,
    export_service,
    job_service,
    prompt_service,
    stage_service,
    story_service,
    talk_service,
)
from ..schemas import CreateStoryRequest, StoryDTO

router = APIRouter(prefix="/api/pipeline", tags=["pipeline"])
log = logging.getLogger(__name__)

_GROUPS = stages.JOB_GROUPS


# ---------- 请求体 ----------

class RegenerateRequest(BaseModel):
    note: str | None = None
    size: str | None = None


class PromptSaveRequest(BaseModel):
    meta: str | None = None
    zh: str | None = None
    en: str | None = None
    size: str | None = None


class PromptGenRequest(BaseModel):
    meta: str | None = None


class PromptTranslateRequest(BaseModel):
    meta: str | None = None
    zh: str


class PromptDraftRequest(BaseModel):
    zh: str | None = None


class PromptOptimizeRequest(BaseModel):
    meta: str | None = None
    zh: str | None = None
    en: str | None = None
    basis: str = "zh"


class ReviewRequest(BaseModel):
    passed: bool
    note: str | None = None


class AdvanceRequest(BaseModel):
    force: bool = False


class StoryTextRequest(BaseModel):
    raw_text: str | None = None
    title: str | None = None


class TalkCallbackRequest(BaseModel):
    task_no: str
    token: str | None = None
    ok: bool = True
    video_url: str | None = None
    video_path: str | None = None
    duration_sec: float | None = None
    crop_box: dict[str, Any] | None = None
    viseme_key: str | None = None
    dh_task_id: str | None = None
    error: str | None = None


class ShotIdsRequest(BaseModel):
    shot_ids: list[int]


class ShotRefsRequest(BaseModel):
    asset_ids: list[int] | None = None
    reset: bool = False


class MainImageRequest(BaseModel):
    asset_id: int


class DeleteAssetsRequest(BaseModel):
    asset_ids: list[int]


class UpscaleRequest(BaseModel):
    asset_id: int
    scale: int = 4


class UpscaleAssetRequest(BaseModel):
    scale: int = 4


class CropBox(BaseModel):
    x: int
    y: int
    w: int
    h: int


class CropRequest(BaseModel):
    asset_id: int
    box: CropBox


class CropAssetRequest(BaseModel):
    box: CropBox


class AbandonRequest(BaseModel):
    abandoned: bool = True


# ---------- 序列化 ----------

def _review_dto(review: Review | None) -> dict[str, Any] | None:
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
        "asset_type": asset.asset_type,
        "ref_type": asset.ref_type,
        "ref_id": asset.ref_id,
        "version": asset.version,
        "url": asset_service.asset_image_url(asset),
        "media_url": talk_service._abs_media(asset.file_path),
        "review_status": asset.review_status,
        "prompt": asset.prompt,
        "repair_prompt": asset.repair_prompt,
        "model_name": asset.model_name,
        "model_params": asset.model_params or {},
        "source_asset_ids": asset.source_asset_ids or [],
        "created_at": asset.created_at.isoformat() if asset.created_at else None,
        "review": _review_dto(asset_service.latest_review(session, asset.id)),
    }


def _versions_dto(session: Session, story_id: int, asset_type: str, ref_type: str, ref_id: str) -> list[dict]:
    return [_asset_dto(session, a) for a in asset_service.list_versions(session, story_id, asset_type, ref_type, ref_id)]


def _current_asset(session: Session, asset_id: int | None) -> Asset | None:
    return session.get(Asset, asset_id) if asset_id else None


def _job_dto(job: Job) -> dict[str, Any]:
    return {
        "id": job.id,
        "story_id": job.story_id,
        "group": job.group,
        "kind": job.kind,
        "ref_type": job.ref_type,
        "ref_id": job.ref_id,
        "status": job.status,
        "priority": job.priority,
        "attempts": job.attempts,
        "max_attempts": job.max_attempts,
        "error": job.error,
        "result": job.result or {},
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        "created_at": job.created_at.isoformat() if job.created_at else None,
    }


def _char_dto(session: Session, c: Character) -> dict[str, Any]:
    return {
        "id": c.id,
        "char_id": c.char_id,
        "name": c.name,
        "age": c.age,
        "status": c.status,
        "appearance": c.appearance,
        "face": c.face,
        "hairstyle": c.hairstyle,
        "outfit": c.outfit,
        "body": c.body,
        "traits": c.traits,
        "personality": c.personality,
        "speaking_style": c.speaking_style,
        "voice": c.voice or {},
        "portrait_prompt": prompt_service.view_data(session, "character", c),
        "current_asset": _asset_dto(session, _current_asset(session, c.current_asset_id)),
        "versions": _versions_dto(session, c.story_id, "CHARACTER", "character", c.char_id),
    }


def _scene_dto(session: Session, s: Scene) -> dict[str, Any]:
    return {
        "id": s.id,
        "scene_id": s.scene_id,
        "name": s.name,
        "status": s.status,
        "structure": s.structure,
        "objects": s.objects,
        "lighting": s.lighting,
        "color": s.color,
        "activity_area": s.activity_area,
        "background_prompt": prompt_service.view_data(session, "scene", s),
        "current_asset": _asset_dto(session, _current_asset(session, s.current_asset_id)),
        "versions": _versions_dto(session, s.story_id, "SCENE", "scene", s.scene_id),
    }


def _shot_refs(session: Session, shot: Shot) -> dict[str, Any]:
    story = session.get(Story, shot.story_id)
    if story is None:
        return {}
    refs: dict[str, Any] = {}
    scene = next((s for s in story.scenes if s.scene_id == shot.scene_id), None)
    if scene is not None and scene.current_asset_id:
        refs["scene"] = _asset_dto(session, session.get(Asset, scene.current_asset_id))
    char_ids = [c for c in (shot.characters or []) if c] + ([shot.speaker_id] if shot.speaker_id else [])
    for cid in char_ids:
        char = next((c for c in story.characters if c.char_id == cid), None)
        if char is not None and char.current_asset_id:
            refs["character"] = _asset_dto(session, session.get(Asset, char.current_asset_id))
            break
    return refs


def _shot_refs_effective(session: Session, story: Story, shot: Shot) -> list[dict[str, Any]]:
    """当前生效的参考图（人工列表或默认角色+场景），带展示标签与地址。"""
    out: list[dict[str, Any]] = []
    for item in board_service.effective_ref_items(session, story, shot):
        asset = session.get(Asset, item["asset_id"])
        if asset is None:
            continue
        out.append({
            **item,
            "url": asset_service.asset_image_url(asset),
            "media_url": talk_service._abs_media(asset.file_path),
        })
    return out


def _main_shared(session: Session, story: Story, shot: Shot) -> dict[str, Any] | None:
    """主图来自其他分镜时给出共享来源（复用同一 asset）。"""
    asset = _current_asset(session, shot.current_asset_id)
    if asset is None or asset.ref_type != "shot" or asset.ref_id == shot.shot_id:
        return None
    owner = next((x for x in story.shots if x.shot_id == asset.ref_id), None)
    return {"from_shot_id": asset.ref_id, "from_sequence": owner.sequence if owner else 0}


def _shot_dto(session: Session, s: Shot) -> dict[str, Any]:
    task = session.get(TalkTask, s.talk_task_id) if s.talk_task_id else None
    story = session.get(Story, s.story_id)
    return {
        "id": s.id,
        "shot_id": s.shot_id,
        "sequence": s.sequence,
        "shot_type": s.shot_type,
        "scene_id": s.scene_id,
        "characters": s.characters or [],
        "speaker_id": s.speaker_id,
        "dialogue": s.dialogue,
        "action": s.action,
        "expression": s.expression,
        "emotion": s.emotion,
        "visual_description": s.visual_description,
        "background_description": s.background_description,
        "composition": s.composition,
        "camera_motion": s.camera_motion,
        "group_tag": s.group_tag or "",
        "status": s.status,
        "needs_talking": bool((s.dialogue or "").strip()),
        "abandoned": bool(s.abandoned),
        "prompt_mode": s.prompt_mode or "single",
        "image_prompt": prompt_service.view_data(session, "shot", s),
        "gen_size": s.gen_size or "",
        "refs_effective": _shot_refs_effective(session, story, s) if story else [],
        "main_shared": _main_shared(session, story, s) if story else None,
        "fusion_asset": _asset_dto(session, _current_asset(session, s.current_asset_id)),
        "fusion_versions": _versions_dto(session, s.story_id, "BOARD", "shot", s.shot_id),
        "refs": _shot_refs(session, s),
        "audio_url": s.audio_url,
        "audio_duration_sec": s.audio_duration_sec,
        "duration_sec": s.duration_sec,
        "estimated_duration": s.estimated_duration,
        "clip_asset": _asset_dto(session, talk_service.current_clip(session, s)),
        "talk_task": talk_service.talk_view(session, task) if task else None,
    }


def _story_dto(session: Session, story: Story) -> dict[str, Any]:
    info = stage_service.gate(session, story)
    return {
        "id": story.id,
        "title": story.title,
        "raw_text": story.raw_text,
        "status": story.status,
        "stage": story.stage,
        "stage_label": stages.stage_label(story.stage),
        "next_stage": stages.next_stage(story.stage),
        "video_target": story.video_target,
        "final_video_url": story.final_video_url,
        "error": story.error,
        "config": story.config or {},
        "gate": info,
        "counts": {
            "characters": len(story.characters),
            "scenes": len(story.scenes),
            "shots": len(story.shots),
            "speaking": len(stage_service.speaking_shots(story)),
            "abandoned": sum(1 for s in story.shots if s.abandoned),
        },
    }


# ---------- 阶段 / 队列 ----------

@router.get("/stages")
def list_stages() -> dict[str, Any]:
    """工作台向导的静态骨架：阶段顺序、中文标签、尺寸映射表。"""
    return {
        "order": stages.STAGE_ORDER,
        "labels": stages.STAGE_LABELS,
        "groups": list(_GROUPS),
        "job_kinds": list(stages.JOB_KINDS),
        "sizes": settings.size_plan,
        "video_target": settings.video_target,
        "review_enabled": settings.review_enabled,
    }


@router.post("/stories", response_model=StoryDTO)
def create_story(req: CreateStoryRequest, session: Session = Depends(get_session)) -> StoryDTO:
    if not req.raw_text.strip():
        raise InvalidOutput("故事原文不能为空")
    story = story_service.create_story(session, req.raw_text, req.title, req.config, req.video_target)
    stage_service.start(session, story)  # 排队扩写/拆分，多任务按入队顺序串行
    session.refresh(story)
    return StoryDTO.model_validate(story)


@router.get("/stories")
def list_stories(session: Session = Depends(get_session)) -> dict[str, Any]:
    stories = session.query(Story).order_by(Story.id.desc()).limit(100).all()
    return {"stories": [_story_dto(session, s) for s in stories], "queue": job_service.queue_view(session, _GROUPS)}


@router.get("/stories/{story_id}", response_model=StoryDTO)
def get_story(story_id: int, session: Session = Depends(get_session)) -> StoryDTO:
    return StoryDTO.model_validate(stage_service.get_story(session, story_id))


@router.get("/stories/{story_id}/stage")
def story_stage(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    """工作台主视图：阶段 + 闸门 + 本阶段任务 + 待办口型任务。"""
    story = stage_service.get_story(session, story_id)
    jobs = job_service.story_jobs(session, story_id)
    script = story.script
    return {
        "story": _story_dto(session, story),
        "script": {
            "content": script.content if script else "",
            "outline": (script.outline or {}) if script else {},
            "model": script.model if script else None,
            "params": (script.params or {}) if script else {},
            "updated_at": script.updated_at.isoformat() if script and script.updated_at else None,
        },
        "jobs": [_job_dto(j) for j in jobs],
        "characters": [_char_dto(session, c) for c in story.characters],
        "scenes": [_scene_dto(session, s) for s in story.scenes],
        "shots": [_shot_dto(session, s) for s in sorted(story.shots, key=lambda x: x.sequence)],
        "talk_tasks": talk_service.list_tasks(session, story_id),
    }


@router.post("/stories/{story_id}/start")
def start_story(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    story = stage_service.get_story(session, story_id)
    return stage_service.start(session, story)


@router.put("/stories/{story_id}/raw")
def edit_story_raw(
    story_id: int, req: StoryTextRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """改原文/标题：拆分后要重跑才生效，所以这里只改数据，不动阶段。"""
    story = story_service.update_story_text(session, story_id, req.raw_text, req.title)
    canvas_service.sync_editor_title(session, story)
    session.commit()
    return _story_dto(session, story)


@router.post("/stories/{story_id}/split")
def resplit_story(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    """只重跑拆分镜（保留人工订正过的剧本），插队执行。"""
    story = stage_service.get_story(session, story_id)
    if story.script is None or not (story.script.content or "").strip():
        raise InvalidOutput("剧本还是空的，先跑「扩写 + 拆分镜」")
    job = job_service.enqueue(
        session, story_id, "SPLIT", group=stages.GROUP_TEXT, manual=True,
        payload={"script_updated_at": story.script.updated_at.isoformat() if story.script.updated_at else None},
    )
    stage_service.refresh(session, story_id)
    return _enqueued([job])


@router.post("/shots/merge")
def merge_shots(req: ShotIdsRequest, session: Session = Depends(get_session)) -> dict[str, Any]:
    """把勾选的镜头合并成一个分镜组：同组共用一张画布图。"""
    result = story_service.merge_shots(session, req.shot_ids)
    _resync_canvas_after_split(session, req.shot_ids)
    return result


@router.post("/shots/unmerge")
def unmerge_shots(req: ShotIdsRequest, session: Session = Depends(get_session)) -> dict[str, Any]:
    """把勾选的镜头移出分镜组，恢复各自出图。"""
    result = story_service.unmerge_shots(session, req.shot_ids)
    _resync_canvas_after_split(session, req.shot_ids)
    return result


def _resync_canvas_after_split(session: Session, shot_ids: list[int]) -> None:
    """合并/拆组后刷新运行态；出图由人工在分镜生成页逐个触发，不自动排队。"""
    if not shot_ids:
        return
    shot = session.get(Shot, shot_ids[0])
    if shot is None:
        return
    stage_service.refresh(session, shot.story_id)


@router.post("/stories/{story_id}/advance")
def advance_story(
    story_id: int, req: AdvanceRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    return stage_service.advance(session, story_id, force=req.force)


@router.post("/stories/{story_id}/regress")
def regress_story(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    return stage_service.regress(session, story_id)


@router.post("/stories/{story_id}/cancel")
def cancel_story(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    return stage_service.cancel(session, story_id)


@router.get("/queue")
def queue(session: Session = Depends(get_session)) -> dict[str, Any]:
    running = (
        session.query(Job).filter(Job.status == "RUNNING").order_by(Job.started_at.desc()).limit(20).all()
    )
    queued = session.query(Job).filter(Job.status == "QUEUED").order_by(Job.priority, Job.id).limit(50).all()
    return {
        "by_group": job_service.queue_view(session, _GROUPS),
        "running": [_job_dto(j) for j in running],
        "queued": [_job_dto(j) for j in queued],
    }


@router.get("/stories/{story_id}/jobs")
def story_jobs(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    return {"jobs": [_job_dto(j) for j in job_service.story_jobs(session, story_id)]}


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    """取消排队中的任务（运行中不可取消，等它跑完）。"""
    job = job_service.cancel(session, job_id)
    try:
        stage_service.refresh(session, job.story_id)
    except Exception:  # noqa: BLE001  取消已生效，刷新失败不影响结论
        session.rollback()
        log.exception("取消任务后刷新阶段运行态失败 story=%s", job.story_id)
    return _job_dto(job)


# ---------- 分镜 / 角色 / 场景 ----------

@router.get("/stories/{story_id}/overview")
def story_overview(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    return story_stage(story_id, session)


@router.get("/stories/{story_id}/characters")
def list_characters(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    story = stage_service.get_story(session, story_id)
    return {"characters": [_char_dto(session, c) for c in story.characters]}


@router.get("/stories/{story_id}/scenes")
def list_scenes(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    story = stage_service.get_story(session, story_id)
    return {"scenes": [_scene_dto(session, s) for s in story.scenes]}


@router.get("/stories/{story_id}/shots")
def list_shots(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    story = stage_service.get_story(session, story_id)
    return {"shots": [_shot_dto(session, s) for s in sorted(story.shots, key=lambda x: x.sequence)]}


# ---------- 人工订正拆分结果 ----------

class EditRequest(BaseModel):
    """字段并集；每类对象只认自己的白名单，其余忽略（见 story_service.EDITABLE）。"""

    name: str | None = None
    age: str | None = None
    appearance: str | None = None
    face: str | None = None
    hairstyle: str | None = None
    outfit: str | None = None
    body: str | None = None
    traits: str | None = None
    personality: str | None = None
    speaking_style: str | None = None
    voice: dict[str, Any] | None = None
    structure: str | None = None
    objects: str | None = None
    lighting: str | None = None
    color: str | None = None
    activity_area: str | None = None
    sequence: int | None = None
    shot_type: str | None = None
    scene_id: str | None = None
    characters: list[str] | None = None
    speaker_id: str | None = None
    dialogue: str | None = None
    action: str | None = None
    expression: str | None = None
    emotion: str | None = None
    visual_description: str | None = None
    background_description: str | None = None
    composition: str | None = None
    camera_motion: str | None = None


@router.put("/characters/{character_id}")
def edit_character(
    character_id: int, req: EditRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    char = story_service.update_record(session, "character", character_id, req.model_dump())
    return _char_dto(session, char)


@router.put("/scenes/{scene_id}")
def edit_scene(scene_id: int, req: EditRequest, session: Session = Depends(get_session)) -> dict[str, Any]:
    scene = story_service.update_record(session, "scene", scene_id, req.model_dump())
    return _scene_dto(session, scene)


@router.put("/shots/{shot_id}/edit")
def edit_shot(shot_id: int, req: EditRequest, session: Session = Depends(get_session)) -> dict[str, Any]:
    shot = story_service.update_record(session, "shot", shot_id, req.model_dump())
    stage_service.refresh(session, shot.story_id)
    return _shot_dto(session, shot)


# ---------- 人工重生成（只入队，priority=0）----------

def _enqueued(jobs: list[Job]) -> dict[str, Any]:
    return {"queued": [_job_dto(j) for j in jobs]}


@router.post("/characters/{character_id}/regenerate")
def regenerate_character(
    character_id: int, req: RegenerateRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    char = session.get(Character, character_id)
    if char is None:
        raise NotFound(f"角色不存在: {character_id}")
    job = job_service.enqueue(
        session, char.story_id, "CHARACTER_ONE", group=stages.GROUP_IMAGE,
        ref_type="character", ref_id=str(char.id), payload={"note": req.note}, manual=True,
    )
    return _enqueued([job])


@router.post("/scenes/{scene_id}/regenerate")
def regenerate_scene(
    scene_id: int, req: RegenerateRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    scene = session.get(Scene, scene_id)
    if scene is None:
        raise NotFound(f"场景不存在: {scene_id}")
    job = job_service.enqueue(
        session, scene.story_id, "SCENE_ONE", group=stages.GROUP_IMAGE,
        ref_type="scene", ref_id=str(scene.id), payload={"note": req.note}, manual=True,
    )
    return _enqueued([job])


# ---------- 提示词三层（元提示词 → 中/英 → 图片）----------

_PROMPT_KINDS = {
    "character": (Character, "角色"),
    "scene": (Scene, "场景"),
    "shot": (Shot, "镜头"),
}


def _prompt_obj(session: Session, kind: str, obj_id: int):
    model, label = _PROMPT_KINDS[kind]
    obj = session.get(model, obj_id)
    if obj is None:
        raise NotFound(f"{label}不存在: {obj_id}")
    return obj


@router.put("/{kind}s/{obj_id}/prompt")
def save_prompt(
    kind: str, obj_id: int, req: PromptSaveRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    if kind not in _PROMPT_KINDS:
        raise InvalidOutput(f"未知提示词类型: {kind}")
    obj = _prompt_obj(session, kind, obj_id)
    data = prompt_service.save(session, kind, obj, meta=req.meta, zh=req.zh, en=req.en)
    if kind == "shot" and req.size:
        obj.gen_size = board_service.check_size(req.size)
    session.commit()
    return data


@router.post("/{kind}s/{obj_id}/prompt/generate")
def generate_prompt(
    kind: str, obj_id: int, req: PromptGenRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """同步调 LLM 重写中/英提示词（云端秒级，直接返回，不入队）。"""
    if kind not in _PROMPT_KINDS:
        raise InvalidOutput(f"未知提示词类型: {kind}")
    obj = _prompt_obj(session, kind, obj_id)
    data = prompt_service.generate(session, kind, obj, meta=req.meta)
    session.commit()
    return data


@router.post("/{kind}s/{obj_id}/prompt/translate")
def translate_prompt(
    kind: str, obj_id: int, req: PromptTranslateRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """把改过的中文提示词翻译成英文，连同元提示词一起保存（同步调 LLM）。"""
    if kind not in _PROMPT_KINDS:
        raise InvalidOutput(f"未知提示词类型: {kind}")
    obj = _prompt_obj(session, kind, obj_id)
    data = prompt_service.translate(session, kind, obj, meta=req.meta, zh=req.zh)
    session.commit()
    return data


@router.post("/{kind}s/{obj_id}/prompt/optimize")
def optimize_prompt(
    kind: str, obj_id: int, req: PromptOptimizeRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """让大模型优化现有中英提示词：只回填输入框，不落库、不自动生成图（同步调 LLM）。"""
    if kind not in _PROMPT_KINDS:
        raise InvalidOutput(f"未知提示词类型: {kind}")
    obj = _prompt_obj(session, kind, obj_id)
    refs: list[str] = []
    if kind == "shot":
        story = session.get(Story, obj.story_id)
        refs = [it["label"] for it in board_service.effective_ref_items(session, story, obj)] if story else []
    return prompt_service.optimize(
        session, kind, obj,
        meta=req.meta, zh=req.zh, en=req.en, refs=refs,
        basis="en" if req.basis == "en" else "zh",
    )


# ---------- 融合图 / 口型（v5.6：不依赖画布）----------

@router.post("/stories/{story_id}/boards/generate")
def generate_boards(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    """补齐缺失的镜头融合图（已确认的直接复用）。"""
    story = stage_service.get_story(session, story_id)
    job = job_service.enqueue(
        session, story.id, "BOARD", group=stages.GROUP_IMAGE, manual=True
    )
    return _enqueued([job])


@router.post("/shots/{shot_id}/regenerate")
def regenerate_shot_image(
    shot_id: int, req: RegenerateRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """按提示词重出这个镜头的分镜图（英文提示词为空不允许自动生成）。"""
    shot = session.get(Shot, shot_id)
    if shot is None:
        raise NotFound(f"镜头不存在: {shot_id}")
    if shot.abandoned:
        raise InvalidOutput("镜头已放弃制作，先恢复制作再生成")
    if not str((shot.image_prompt or {}).get("en") or "").strip():
        raise InvalidOutput("这个镜头还没写英文提示词：先点「提示词」编写并保存，再生成图")
    size = board_service.check_size(req.size) if req.size else ""
    if size:
        shot.gen_size = size
    job = job_service.enqueue(
        session, shot.story_id, "BOARD_ONE", group=stages.GROUP_IMAGE,
        ref_type="shot", ref_id=str(shot.id), payload={"note": req.note, "size": size or None}, manual=True,
    )
    return _enqueued([job])


@router.post("/shots/{shot_id}/talk")
def submit_shot_talk(shot_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    """以镜头融合图 + 配音推数字人（同步；重试即重新提交，任务号幂等）。"""
    return board_service.submit_shot_talk(session, shot_id)


@router.post("/shots/{shot_id}/audio/regenerate")
def regenerate_shot_audio(shot_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    shot = session.get(Shot, shot_id)
    if shot is None:
        raise NotFound(f"镜头不存在: {shot_id}")
    job = job_service.enqueue(
        session, shot.story_id, "AUDIO_ONE", group=stages.GROUP_AUDIO,
        ref_type="shot", ref_id=str(shot.id), manual=True,
    )
    return _enqueued([job])


# ---------- 分镜生成：参考图 / 主图 / 放弃制作 / 提示词草稿 ----------

def _asset_dims(asset: Asset) -> dict[str, int]:
    """资产生成尺寸（来自 model_params.size 的 WxH），供弹窗缩略图角标显示。"""
    size = str((asset.model_params or {}).get("size") or "").lower()
    try:
        w, h = (int(v) for v in size.split("x", 1))
    except (ValueError, TypeError):
        return {}
    return {"width": w, "height": h}


def _enrich_asset(session: Session, asset_id: int) -> dict[str, Any] | None:
    asset = session.get(Asset, asset_id)
    if asset is None:
        return None
    return {
        "url": asset_service.asset_image_url(asset),
        "media_url": talk_service._abs_media(asset.file_path),
        **_asset_dims(asset),
    }


@router.get("/shots/{shot_id}/ref-candidates")
def shot_ref_candidates(shot_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    """参考图弹窗候选：角色图 / 场景图 / 其他分镜图（宫格 + 角标）。"""
    data = board_service.ref_candidates(session, shot_id)
    for group in ("characters", "scenes", "shots"):
        for cell in data[group]:
            cell.update(_enrich_asset(session, cell["asset_id"]) or {})
    return data


@router.put("/shots/{shot_id}/refs")
def save_shot_refs(shot_id: int, req: ShotRefsRequest, session: Session = Depends(get_session)) -> dict[str, Any]:
    """保存镜头参考图；reset=true 恢复默认（角色图+场景图），空列表=显式清空（改走文生图）。"""
    if req.reset:
        board_service.reset_shot_refs(session, shot_id)
    else:
        board_service.save_shot_refs(session, shot_id, req.asset_ids or [])
    return _shot_dto(session, session.get(Shot, shot_id))


@router.get("/shots/{shot_id}/main-candidates")
def shot_main_candidates(shot_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    """主图弹窗候选：本镜头全部版本 + 其他分镜主图（可共享）。"""
    data = board_service.main_candidates(session, shot_id)
    for cell in data["own"]:
        cell.update(_enrich_asset(session, cell["asset_id"]) or {})
    for cell in data["others"]:
        cell.update(_enrich_asset(session, cell["asset_id"]) or {})
    return data


@router.get("/shots/{shot_id}/talk-videos")
def shot_talk_videos(shot_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    """镜头说话视频历史：全部成片版本（新→旧）+ 当前采用标记。"""
    return talk_service.list_shot_videos(session, shot_id)


@router.post("/shots/{shot_id}/talk-videos/adopt")
def adopt_talk_video(
    shot_id: int, req: MainImageRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """把历史成片设为该镜头采用的分镜视频（合成导出按它取片）。"""
    return talk_service.adopt_video(session, shot_id, req.asset_id)


@router.post("/shots/{shot_id}/talk-videos/delete")
def delete_talk_videos(
    shot_id: int, req: DeleteAssetsRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """删除历史成片（当前采用的版本拒删，需先切换）。"""
    return talk_service.delete_videos(session, shot_id, req.asset_ids)


@router.post("/shots/{shot_id}/main")
def set_shot_main(shot_id: int, req: MainImageRequest, session: Session = Depends(get_session)) -> dict[str, Any]:
    board_service.set_main_image(session, shot_id, req.asset_id)
    return _shot_dto(session, session.get(Shot, shot_id))


@router.post("/shots/{shot_id}/versions/delete")
def delete_shot_versions(
    shot_id: int, req: DeleteAssetsRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """多选删除本镜头已生成的分镜图版本；仍被主图 / 说话视频 / 参考图引用的整体拒删。"""
    return board_service.delete_versions(session, shot_id, req.asset_ids)


@router.post("/shots/{shot_id}/versions/upscale")
def upscale_shot_version(
    shot_id: int, req: UpscaleRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """对所选版本做整数倍超分（本机 Real-ESRGAN），产出新版本并自动成为主图。"""
    return board_service.upscale_version(session, shot_id, req.asset_id, req.scale)


@router.post("/shots/{shot_id}/versions/crop")
def crop_shot_version(
    shot_id: int, req: CropRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """对所选版本按框裁剪（x/y/w/h 为源图像素），产出新版本并自动成为主图。"""
    return board_service.crop_version(session, shot_id, req.asset_id, req.box.model_dump())


@router.post("/shots/{shot_id}/abandon")
def abandon_shot(shot_id: int, req: AbandonRequest, session: Session = Depends(get_session)) -> dict[str, Any]:
    board_service.set_abandoned(session, shot_id, req.abandoned)
    stage_service.refresh(session, session.get(Shot, shot_id).story_id)
    return _shot_dto(session, session.get(Shot, shot_id))


@router.post("/shots/{shot_id}/prompt/draft")
def draft_shot_prompt(
    shot_id: int, req: PromptDraftRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """AI 提示词草稿：只回填输入框，不落库、不自动生成图（同步调 LLM）。"""
    shot = session.get(Shot, shot_id)
    if shot is None:
        raise NotFound(f"镜头不存在: {shot_id}")
    story = session.get(Story, shot.story_id)
    refs = [it["label"] for it in board_service.effective_ref_items(session, story, shot)] if story else []
    return prompt_service.draft(
        session, "shot", shot,
        zh=req.zh, refs=refs,
    )


@router.post("/stories/{story_id}/render")
def render_story(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    """逐镜头合成成片入队（分镜生成页顶栏「合成导出」的合成半步）。"""
    story = stage_service.get_story(session, story_id)
    job = job_service.enqueue(session, story.id, "CLIP", group=stages.GROUP_VIDEO, manual=True)
    return _enqueued([job])


@router.post("/stories/{story_id}/compose")
def compose_story(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    """合成导出：先补静默/跳过镜头的成片，再打包素材包（video 组串行，单任务完成两步）。"""
    story = stage_service.get_story(session, story_id)
    job = job_service.enqueue(session, story.id, "EXPORT", group=stages.GROUP_VIDEO, manual=True)
    return _enqueued([job])


# ---------- 审核 ----------

@router.post("/assets/{asset_id}/review")
def review_asset(
    asset_id: int, req: ReviewRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    asset = asset_service.apply_human_review(session, asset_id, req.passed, req.note)
    stage_service.refresh(session, asset.story_id)
    return {"asset_id": asset.id, "review_status": asset.review_status}


@router.post("/assets/{asset_id}/use")
def use_asset_version(asset_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    asset = asset_service.use_version(session, asset_id)
    stage_service.refresh(session, asset.story_id)
    return {"asset_id": asset.id, "version": asset.version, "review_status": asset.review_status}


@router.post("/assets/{asset_id}/upscale")
def upscale_asset_version(
    asset_id: int, req: UpscaleAssetRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """参考图弹窗用：超分角色图 / 场景图 / 分镜图，形成新版本（角色/场景自动设为当前）。"""
    return board_service.upscale_asset(session, asset_id, req.scale)


@router.post("/assets/{asset_id}/crop")
def crop_asset_image(
    asset_id: int, req: CropAssetRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """参考图弹窗用：按框裁剪角色图 / 场景图 / 分镜图，形成新版本（角色/场景自动设为当前）。"""
    return board_service.crop_asset(session, asset_id, req.box.model_dump())


@router.get("/assets/{asset_id}")
def get_asset(asset_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    asset = asset_service.get_asset(session, asset_id)
    siblings = asset_service.list_versions(
        session, asset.story_id, asset.asset_type, asset.ref_type, asset.ref_id
    )
    return {"asset": _asset_dto(session, asset), "versions": [_asset_dto(session, a) for a in siblings]}


# ---------- 画布（图节点 / 视频节点 / 视觉依赖）----------

class CanvasNodeUpdate(BaseModel):
    prompt: str | None = None
    x: int | None = None
    y: int | None = None


class CanvasGenerateRequest(BaseModel):
    note: str | None = None
    allow_missing_refs: bool = False


class CanvasTalkRequest(BaseModel):
    shot_id: int


class CanvasUseRequest(BaseModel):
    asset_id: int


def _node_adopted(session: Session, node: CanvasNode) -> bool:
    asset = _current_asset(session, node.current_asset_id)
    return bool(asset and asset.review_status == "APPROVED")


def _canvas_node_dto(session: Session, story: Story, node: CanvasNode) -> dict[str, Any]:
    base = {
        "id": node.id,
        "node_key": node.node_key,
        "kind": node.kind,
        "group_tag": node.group_tag,
        "shot_id": node.shot_id,
        "prompt": node.prompt,
        "prompt_zh": node.prompt_zh,
        "status": node.status,
        "error": node.error,
        "x": node.x,
        "y": node.y,
    }
    if node.kind == "IMAGE":
        members = canvas_service.node_members(session, story, node)
        refs, labels, missing = canvas_service.node_refs(session, story, node)
        base.update(
            {
                "current_asset": _asset_dto(session, _current_asset(session, node.current_asset_id)),
                "versions": [_asset_dto(session, a) for a in canvas_service.node_versions(session, node)],
                "refs": [
                    {"asset_id": a.id, "label": labels[i], "url": asset_service.asset_image_url(a)}
                    for i, a in enumerate(refs)
                ],
                "missing_upstream": missing,
                "shots": [
                    {
                        "id": m.id,
                        "sequence": m.sequence,
                        "speaker_id": m.speaker_id,
                        "dialogue": m.dialogue,
                        "needs_talking": bool((m.dialogue or "").strip()),
                    }
                    for m in members
                ],
                "talk": None,
                "clip_asset": None,
            }
        )
    else:
        shot = session.get(Shot, node.shot_id) if node.shot_id else None
        task = canvas_service.latest_talk_task(session, shot) if shot else None
        base.update(
            {
                "current_asset": None,
                "versions": [],
                "refs": [],
                "missing_upstream": [],
                "shots": [],
                "talk": talk_service.talk_view(session, task) if task else None,
                "clip_asset": _asset_dto(
                    session, talk_service.current_clip(session, shot)
                ) if shot else None,
            }
        )
    return base


@router.get("/stories/{story_id}/canvas")
def get_canvas(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    """画布主视图：全部节点 + 依赖边 + 采用/成片统计 + 闸门 + 原画布入口。"""
    story = stage_service.get_story(session, story_id)
    canvas_service.ensure_editor_canvas(session, story)
    canvas_service.pull_editor_images(session, story)
    nodes = (
        session.query(CanvasNode)
        .filter(CanvasNode.story_id == story_id)
        .order_by(CanvasNode.id)
        .all()
    )
    edges = (
        session.query(CanvasEdge)
        .filter(CanvasEdge.story_id == story_id)
        .order_by(CanvasEdge.id)
        .all()
    )
    image_nodes = [n for n in nodes if n.kind == "IMAGE"]
    video_nodes = [n for n in nodes if n.kind == "VIDEO"]
    video_done = 0
    for node in video_nodes:
        shot = session.get(Shot, node.shot_id) if node.shot_id else None
        task = canvas_service.latest_talk_task(session, shot) if shot else None
        if task is not None and task.status == "DONE":
            video_done += 1
    return {
        "story_id": story_id,
        "stage": story.stage,
        "video_target": settings.video_target,
        "size": settings.comp_size,
        "editor": canvas_service.editor_meta(story),
        "nodes": [_canvas_node_dto(session, story, n) for n in nodes],
        "edges": [{"id": e.id, "source_id": e.source_id, "target_id": e.target_id} for e in edges],
        "stats": {
            "image_nodes": len(image_nodes),
            "image_adopted": sum(1 for n in image_nodes if _node_adopted(session, n)),
            "video_nodes": len(video_nodes),
            "video_done": video_done,
        },
        "gate": stage_service.gate(session, story),
    }


@router.post("/stories/{story_id}/canvas/sync")
def sync_canvas(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    """手动重同步：补齐原画布节点 + 回流采用图 + 补生成缺失提示词。"""
    story = stage_service.get_story(session, story_id)
    result = canvas_service.sync_canvas(session, story)
    canvas_service.ensure_editor_canvas(session, story)
    pulled = canvas_service.pull_editor_images(session, story)
    job = job_service.enqueue(session, story_id, "NODE_PROMPT", group=stages.GROUP_TEXT)
    return {
        "sync": result,
        "pulled": pulled,
        "editor": canvas_service.editor_meta(story),
        "prompt_job": _job_dto(job),
    }


@router.put("/canvas/nodes/{node_id}")
def update_canvas_node(
    node_id: int, req: CanvasNodeUpdate, session: Session = Depends(get_session)
) -> dict[str, Any]:
    node = session.get(CanvasNode, node_id)
    if node is None:
        raise NotFound(f"画布节点不存在: {node_id}")
    if req.prompt is not None:
        node.prompt = req.prompt.strip()
    if req.x is not None:
        node.x = req.x
    if req.y is not None:
        node.y = req.y
    session.commit()
    return {"node_id": node.id}


@router.post("/canvas/nodes/{node_id}/prompt")
def regenerate_canvas_prompt(node_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    """重新调用 LLM 生成节点提示词（云端，秒级，直接返回）。"""
    return canvas_service.regenerate_prompt(session, node_id)


@router.post("/canvas/nodes/{node_id}/generate")
def generate_canvas_node(
    node_id: int, req: CanvasGenerateRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """入队生成分镜图；上游未采用只提示，确认后带 allow_missing_refs 再提交。"""
    node = session.get(CanvasNode, node_id)
    if node is None:
        raise NotFound(f"画布节点不存在: {node_id}")
    if node.kind != "IMAGE":
        raise InvalidOutput("只有图片节点可以生成图片")
    if not (node.prompt or "").strip():
        raise InvalidOutput("提示词还没生成好，先生成提示词")
    story = stage_service.get_story(session, node.story_id)
    _refs, _labels, missing = canvas_service.node_refs(session, story, node)
    if missing and not req.allow_missing_refs:
        raise InvalidOutput("上游分镜图片还未采用：" + "、".join(missing) + "（确认后可强制生成）")
    job = job_service.enqueue(
        session, node.story_id, "NODE_IMAGE", group=stages.GROUP_IMAGE,
        ref_type="node", ref_id=str(node.id),
        payload={"note": req.note, "allow_missing_refs": req.allow_missing_refs}, manual=True,
    )
    return _enqueued([job])


@router.post("/canvas/nodes/{node_id}/use")
def use_canvas_asset(
    node_id: int, req: CanvasUseRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    node = canvas_service.adopt_node_asset(session, node_id, req.asset_id)
    stage_service.refresh(session, node.story_id)
    return {"node_id": node.id, "current_asset_id": node.current_asset_id}


@router.post("/canvas/nodes/{node_id}/talk")
def create_canvas_talk(
    node_id: int, req: CanvasTalkRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """图片节点「+」：给组内某个说话镜头建视频节点并入队 TALK。"""
    node = canvas_service.create_video_node(session, node_id, req.shot_id)
    return {"node_id": node.id, "node_key": node.node_key, "status": node.status}


@router.post("/canvas/nodes/{node_id}/retry")
def retry_canvas_node(node_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    node = session.get(CanvasNode, node_id)
    if node is None:
        raise NotFound(f"画布节点不存在: {node_id}")
    if node.kind == "VIDEO":
        job = job_service.enqueue(
            session, node.story_id, "TALK", group=stages.GROUP_VIDEO,
            ref_type="node", ref_id=str(node.id), manual=True,
        )
    else:
        job = job_service.enqueue(
            session, node.story_id, "NODE_IMAGE", group=stages.GROUP_IMAGE,
            ref_type="node", ref_id=str(node.id),
            payload={"note": None, "allow_missing_refs": True}, manual=True,
        )
    node.status = "QUEUED"
    node.error = None
    session.commit()
    return _enqueued([job])


@router.delete("/canvas/nodes/{node_id}")
def delete_canvas_node(node_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    return canvas_service.delete_video_node(session, node_id)


# ---------- 口型任务（数字人交接）----------

@router.get("/talk-tasks")
def list_talk_tasks(story_id: int | None = None, session: Session = Depends(get_session)) -> dict[str, Any]:
    return {"tasks": talk_service.list_tasks(session, story_id)}


@router.get("/talk-tasks/{task_no}")
def get_talk_task(task_no: str, session: Session = Depends(get_session)) -> dict[str, Any]:
    return talk_service.talk_view(session, talk_service.get_task(session, task_no))


@router.post("/talk-tasks/{task_no}/rendering")
def mark_talk_rendering(
    task_no: str, req: TalkCallbackRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    task = talk_service.mark_rendering(session, task_no, dh_task_id=req.dh_task_id, viseme_key=req.viseme_key)
    return talk_service.talk_view(session, task)


@router.post("/talk-tasks/{task_no}/skip")
def skip_talk_task(task_no: str, req: TalkCallbackRequest, session: Session = Depends(get_session)) -> dict[str, Any]:
    task = talk_service.skip_task(session, task_no, req.error or "")
    return talk_service.talk_view(session, task)


@router.post("/talk-callback")
def talk_callback(req: TalkCallbackRequest, session: Session = Depends(get_session)) -> dict[str, Any]:
    """数字人回写整帧成片：落 CLIP 资产并刷新画布视频节点状态。"""
    task = talk_service.ingest_callback(
        session,
        req.task_no,
        token=req.token,
        ok=req.ok,
        video_url=req.video_url,
        video_path=req.video_path,
        duration_sec=req.duration_sec,
        crop_box=req.crop_box,
        viseme_key=req.viseme_key,
        dh_task_id=req.dh_task_id,
        error=req.error,
    )
    stage_service.refresh(session, task.story_id)
    return talk_service.talk_view(session, task)


# ---------- 素材交付 ----------

@router.post("/stories/{story_id}/export")
def export_story(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    story = stage_service.get_story(session, story_id)
    return export_service.export_materials(session, story.id)


@router.get("/stories/{story_id}/materials")
def story_materials(story_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    """素材浏览：按镜头顺序列出成片、时长、台词与导出包位置（已放弃镜头不计入）。"""
    story = stage_service.get_story(session, story_id)
    shots = [s for s in sorted(story.shots, key=lambda x: x.sequence) if not s.abandoned]
    items = []
    for idx, shot in enumerate(shots, start=1):
        clip = talk_service.current_clip(session, shot)
        items.append(
            {
                "index": idx,
                "shot_id": shot.shot_id,
                "sequence": shot.sequence,
                "dialogue": shot.dialogue,
                "duration_sec": shot.duration_sec,
                "clip": _asset_dto(session, clip),
            }
        )
    export = dict((story.config or {}).get("export") or {})
    if export.get("folder"):
        export["zip_media_url"] = talk_service._abs_media(export.get("zip_path"))
    return {
        "story_id": story_id,
        "video_target": story.video_target,
        "sizes": settings.size_plan,
        "clips": items,
        "ready": sum(1 for i in items if i["clip"]),
        "total": len(items),
        "export": export,
        "gate": stage_service.gate(session, story),
    }


# ---------- 音色管理 ----------

@router.get("/voices")
def list_voices(
    keyword: str | None = None,
    gender: str | None = None,
    language: str | None = None,
    age_group: str | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """列出可用音色：火山内置（多条件检索透传 video-cutter）+ 自定义克隆。"""
    import requests
    from ..adapters.tts import TtsAdapter
    adapter = TtsAdapter()
    if not adapter.health():
        return {"volcano": [], "custom": [], "total": 0, "error": "TTS 代理不可达"}

    params = {
        k: v.strip()
        for k, v in (
            ("keyword", keyword), ("gender", gender), ("language", language),
            ("age_group", age_group), ("model", model),
        )
        if v and v.strip() and v.strip() != "全部"
    }
    volcano: list[dict] = []
    custom: list[dict] = []
    total = 0
    try:
        resp = requests.get(f"{adapter.base_url}/api/sound/volc/voices", params=params, timeout=10)
        if resp.status_code < 300:
            data = resp.json().get("data", {})
            volcano = data.get("voices", [])
            total = int(data.get("total") or len(volcano))
    except Exception as exc:
        log.warning("获取火山音色列表失败: %s", exc)

    try:
        resp = requests.get(f"{adapter.base_url}/api/sound/voices", timeout=10)
        if resp.status_code < 300:
            data = resp.json().get("data", {})
            custom = data.get("voices", [])
    except Exception as exc:
        log.warning("获取自定义音色列表失败: %s", exc)

    return {"volcano": volcano, "custom": custom, "total": total}


class VoicePreviewRequest(BaseModel):
    voice_type: str
    text: str = "你好，我是这个角色专属的配音，听听看效果怎么样。"


@router.post("/voices/preview")
def preview_voice(req: VoicePreviewRequest) -> dict[str, Any]:
    """用指定音色合成一段预览音频。"""
    from ..adapters.tts import TtsAdapter
    adapter = TtsAdapter()
    try:
        result = adapter.synthesize(req.text, req.voice_type, title="voice_preview")
        return {
            "url": result.url,
            "media_url": result.url,
            "duration_sec": result.duration_sec,
            "voice_type": req.voice_type,
            "voice_name": result.voice_name,
        }
    except Exception as exc:
        raise InvalidOutput(f"音色预览失败: {exc}")


@router.post("/voices/clone")
async def clone_voice(
    voice_name: str = Form(...),
    voice_text: str = Form(""),
    voice_feature: str = Form(""),
    file: UploadFile = File(...),
) -> dict[str, Any]:
    """上传音频文件创建克隆音色。"""
    import requests as http_requests
    from ..adapters.tts import TtsAdapter

    adapter = TtsAdapter()
    if not adapter.health():
        raise InvalidOutput("TTS 代理不可达")

    try:
        content = await file.read()
        resp = http_requests.post(
            f"{adapter.base_url}/api/sound/voices/add",
            data={"voice_name": voice_name, "voice_text": voice_text, "voice_feature": voice_feature},
            files={"file": (file.filename, content, file.content_type)},
            timeout=60,
        )
        if resp.status_code >= 300:
            raise InvalidOutput(f"克隆失败: HTTP {resp.status_code} {resp.text[:200]}")

        result = resp.json()
        if not result.get("success"):
            raise InvalidOutput(f"克隆失败: {result.get('detail') or result.get('message')}")

        return result.get("data", {})
    except InvalidOutput:
        raise
    except Exception as exc:
        raise InvalidOutput(f"克隆失败: {exc}")


@router.post("/upload")
async def upload_file(
    file: UploadFile = File(...),
    prefix: str = Form("pipeline/uploads/"),
) -> dict[str, Any]:
    """上传文件到 asset-store，返回本地路径和 URL。用于声音克隆参考音频等。"""
    import tempfile
    from pathlib import Path
    from ..adapters.storage import upload_file as storage_upload

    content = await file.read()
    suffix = Path(file.filename or "file").suffix or ".wav"

    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(content)
        tmp_path = tmp.name

    try:
        asset = storage_upload(tmp_path, prefix=prefix)
        return {
            "path": tmp_path,
            "url": asset.url,
            "size": asset.size,
            "content_type": asset.content_type,
        }
    except Exception as exc:
        Path(tmp_path).unlink(missing_ok=True)
        raise InvalidOutput(f"上传失败: {exc}")
