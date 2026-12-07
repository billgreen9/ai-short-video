"""资产领域服务：生图 → 落库 → 审核闭环 → 版本管理 / 当前资产指向。

状态机（§6.2）：CANDIDATE → REVIEWING → APPROVED / REVIEW_FAILED；
不通过则带修正 Prompt 出新版本，旧版本与审核记录全部留档，不物理删除。
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session

from ..adapters.image import ImageAdapter
from ..adapters.review import ReviewAdapter, ReviewResult
from ..adapters.storage import download_url, local_asset_path, upload_file
from ..common.errors import NotFound
from ..config import settings
from ..db.models import Asset, Character, Review, Scene, Shot, Story
from ..prompts.image import build_character_prompt, build_composition_prompt, build_scene_prompt
from ..tools.runner import ToolGroup, ToolRunner

log = logging.getLogger(__name__)

runner = ToolRunner()


@dataclass
class GenerateOutcome:
    asset_id: int | None
    status: str
    attempts: int
    review: ReviewResult | None = None


def _next_version(session: Session, story_id: int, asset_type: str, ref_type: str, ref_id: str) -> int:
    last = (
        session.query(Asset.version)
        .filter(
            Asset.story_id == story_id,
            Asset.asset_type == asset_type,
            Asset.ref_type == ref_type,
            Asset.ref_id == ref_id,
        )
        .order_by(Asset.version.desc())
        .first()
    )
    return (last[0] + 1) if last else 1


def _context_for_character(c: Character) -> str:
    return "；".join(p for p in [c.name, c.age, c.appearance, c.face, c.hairstyle, c.outfit, c.body] if p)


def _context_for_scene(s: Scene) -> str:
    return "；".join(p for p in [s.name, s.structure, s.objects, s.lighting, s.color, s.activity_area] if p)


def _persist_candidate(
    session: Session,
    *,
    story_id: int,
    asset_type: str,
    ref_type: str,
    ref_id: str,
    version: int,
    image_bytes: bytes,
    prompt: str,
    repair_prompt: str | None,
    model_name: str,
    size: str,
    source_asset_ids: list[int] | None = None,
) -> Asset:
    suffix = {
        "CHARACTER": "portrait.png",
        "SCENE": "background.png",
        "COMPOSITION": "composition.png",
    }.get(asset_type, "image.png")
    path = local_asset_path(story_id, asset_type, ref_id, version, suffix)
    with open(path, "wb") as fh:
        fh.write(image_bytes)

    url: str | None = None
    uploaded_size: int | None = None
    try:
        uploaded = upload_file(path)
        url = uploaded.url
        uploaded_size = uploaded.size
    except Exception as exc:  # noqa: BLE001  上传失败不阻断本地留档，页面回退本地路径
        log.warning("资产上传 asset-store 失败，保留本地文件: %s", exc)

    asset = Asset(
        story_id=story_id,
        asset_type=asset_type,
        ref_type=ref_type,
        ref_id=ref_id,
        version=version,
        file_path=path,
        url=url,
        prompt=prompt,
        repair_prompt=repair_prompt,
        model_name=model_name,
        model_params={"size": size},
        source_asset_ids=source_asset_ids or [],
        review_status="CANDIDATE",
    )
    session.add(asset)
    session.flush()
    return asset


def _record_review(session: Session, asset: Asset, result: ReviewResult) -> None:
    session.add(
        Review(
            asset_id=asset.id,
            version=asset.version,
            passed=result.passed,
            score=result.score,
            issues=result.issues,
            repair_suggestion=result.repair_suggestion,
            reviewer_model=result.reviewer_model,
            raw_response=result.raw,
        )
    )
    asset.review_status = "APPROVED" if result.passed else "REVIEW_FAILED"


def _generate_loop(
    session: Session,
    *,
    story_id: int,
    asset_type: str,
    ref_type: str,
    ref_id: str,
    prompt_builder,
    context: str,
    size: str,
    adapter: ImageAdapter,
    render,
    source_asset_ids: list[int] | None = None,
    force: bool = False,
) -> GenerateOutcome:
    # 断点恢复：非强制重生成时，已有通过审核的资产直接复用，不重复烧模型。
    if not force:
        approved = [
            a
            for a in list_versions(session, story_id, asset_type, ref_type, ref_id)
            if a.review_status == "APPROVED"
        ]
        if approved:
            last = approved[-1]
            log.info("复用已通过资产 asset_id=%s %s/%s", last.id, asset_type, ref_id)
            return GenerateOutcome(asset_id=last.id, status="READY", attempts=0, review=None)

    max_attempts = settings.review_max_retries + 1
    repair_notes: list[str] = []
    last_result: ReviewResult | None = None
    last_asset: Asset | None = None

    for attempt in range(1, max_attempts + 1):
        version = _next_version(session, story_id, asset_type, ref_type, ref_id)
        prompt = prompt_builder(repair_notes=repair_notes)
        runner.acquire_group(ToolGroup.IMAGE)
        try:
            image_bytes = render(prompt)
            asset = _persist_candidate(
                session,
                story_id=story_id,
                asset_type=asset_type,
                ref_type=ref_type,
                ref_id=ref_id,
                version=version,
                image_bytes=image_bytes,
                prompt=prompt,
                repair_prompt="；".join(repair_notes) or None,
                model_name=adapter.provider,
                size=size,
                source_asset_ids=source_asset_ids or [],
            )
            last_asset = asset
            review = ReviewAdapter().review(asset_type, asset.file_path or "", context)
        finally:
            runner.release_group(ToolGroup.IMAGE)

        last_result = review
        _record_review(session, asset, review)
        session.commit()

        if review.passed:
            return GenerateOutcome(asset_id=asset.id, status="READY", attempts=attempt, review=review)

        repair_notes = review.repair_suggestion or [i.get("description", "") for i in review.issues]
        repair_notes = [n for n in repair_notes if n]
        log.info("资产未通过审核 version=%s issues=%s", version, review.issues)

    return GenerateOutcome(
        asset_id=last_asset.id if last_asset else None,
        status="REVIEW_FAILED",
        attempts=max_attempts,
        review=last_result,
    )


def generate_character_assets(session: Session, story_id: int) -> dict:
    story = session.get(Story, story_id)
    if story is None:
        raise NotFound(f"故事不存在: {story_id}")
    adapter = ImageAdapter()
    summary: dict[str, str] = {}

    for char in story.characters:
        outcome = _generate_loop(
            session,
            story_id=story_id,
            asset_type="CHARACTER",
            ref_type="character",
            ref_id=char.char_id,
            prompt_builder=lambda repair_notes: build_character_prompt(char, repair_notes),
            context=_context_for_character(char),
            size=settings.char_size,
            adapter=adapter,
            render=lambda prompt, s=settings.char_size: adapter.text_to_image(prompt, s),
        )
        char.status = outcome.status
        if out := outcome.asset_id:
            char.current_asset_id = out
        session.commit()
        summary[char.char_id] = outcome.status

    return summary


def generate_scene_assets(session: Session, story_id: int) -> dict:
    story = session.get(Story, story_id)
    if story is None:
        raise NotFound(f"故事不存在: {story_id}")
    adapter = ImageAdapter()
    summary: dict[str, str] = {}

    for scene in story.scenes:
        outcome = _generate_loop(
            session,
            story_id=story_id,
            asset_type="SCENE",
            ref_type="scene",
            ref_id=scene.scene_id,
            prompt_builder=lambda repair_notes: build_scene_prompt(scene, repair_notes),
            context=_context_for_scene(scene),
            size=settings.scene_size,
            adapter=adapter,
            render=lambda prompt, s=settings.scene_size: adapter.text_to_image(prompt, s),
        )
        scene.status = outcome.status
        if out := outcome.asset_id:
            scene.current_asset_id = out
        session.commit()
        summary[scene.scene_id] = outcome.status

    story.status = "ASSETS_READY"
    session.commit()
    return summary


# ---------- 手动重生成（D13）----------

def regenerate_character(session: Session, character_id: int, note: str | None = None) -> GenerateOutcome:
    char = session.get(Character, character_id)
    if char is None:
        raise NotFound(f"角色不存在: {character_id}")
    base_notes = [note] if note and note.strip() else []
    adapter = ImageAdapter()
    outcome = _generate_loop(
        session,
        story_id=char.story_id,
        asset_type="CHARACTER",
        ref_type="character",
        ref_id=char.char_id,
        prompt_builder=lambda repair_notes: build_character_prompt(char, base_notes + repair_notes),
        context=_context_for_character(char),
        size=settings.char_size,
        adapter=adapter,
        render=lambda prompt, s=settings.char_size: adapter.text_to_image(prompt, s),
        force=True,
    )
    char.status = outcome.status
    if out := outcome.asset_id:
        char.current_asset_id = out
    session.commit()
    return outcome


def regenerate_scene(session: Session, scene_id: int, note: str | None = None) -> GenerateOutcome:
    scene = session.get(Scene, scene_id)
    if scene is None:
        raise NotFound(f"场景不存在: {scene_id}")
    base_notes = [note] if note and note.strip() else []
    adapter = ImageAdapter()
    outcome = _generate_loop(
        session,
        story_id=scene.story_id,
        asset_type="SCENE",
        ref_type="scene",
        ref_id=scene.scene_id,
        prompt_builder=lambda repair_notes: build_scene_prompt(scene, base_notes + repair_notes),
        context=_context_for_scene(scene),
        size=settings.scene_size,
        adapter=adapter,
        render=lambda prompt, s=settings.scene_size: adapter.text_to_image(prompt, s),
        force=True,
    )
    scene.status = outcome.status
    if out := outcome.asset_id:
        scene.current_asset_id = out
    session.commit()
    return outcome


# ---------- 融合图（Phase 3）----------

def _ensure_local(session: Session, asset: Asset) -> str | None:
    """确保资产有本地文件；只有远端 url 时下载到本地中转。"""
    if asset.file_path and Path(asset.file_path).exists():
        return asset.file_path
    if asset.url:
        dest = str(settings.media_root / str(asset.story_id) / "misc" / f"asset_{asset.id}.png")
        try:
            asset.file_path = download_url(asset.url, dest)
            session.flush()
            return asset.file_path
        except Exception as exc:  # noqa: BLE001
            log.warning("参考图下载失败 asset_id=%s: %s", asset.id, exc)
    return None


def _resolve_composition_refs(session: Session, story: Story, shot: Shot) -> tuple[list[Asset], list[str], str]:
    """聚合参考资产：角色标准图（优先）+ 场景底图，≤4 张。"""
    char_ids: list[str] = []
    for cid in (shot.characters or []):
        if cid and cid not in char_ids:
            char_ids.append(cid)
    if shot.speaker_id and shot.speaker_id not in char_ids:
        char_ids.append(shot.speaker_id)

    refs: list[Asset] = []
    char_names: list[str] = []
    char_map = {c.char_id: c for c in story.characters}
    for cid in char_ids:
        char = char_map.get(cid)
        if char and char.current_asset_id:
            asset = session.get(Asset, char.current_asset_id)
            if asset:
                refs.append(asset)
                char_names.append(char.name or cid)

    scene_name = ""
    scene_map = {s.scene_id: s for s in story.scenes}
    scene = scene_map.get(shot.scene_id or "")
    if scene:
        scene_name = scene.name or scene.scene_id
        if scene.current_asset_id:
            asset = session.get(Asset, scene.current_asset_id)
            if asset:
                refs.append(asset)

    return refs[:4], char_names, scene_name


def _composition_context(shot: Shot, scene_name: str, char_names: list[str]) -> str:
    return "；".join(
        p for p in [
            f"场景：{scene_name}" if scene_name else "",
            f"角色：{'、'.join(char_names)}" if char_names else "",
            shot.visual_description,
            shot.background_description,
            shot.action,
            shot.expression,
            shot.emotion,
            shot.dialogue,
        ] if p
    )


def _build_composition(
    session: Session,
    *,
    story: Story,
    shot: Shot,
    note: str | None = None,
    force: bool = False,
) -> GenerateOutcome:
    refs, char_names, scene_name = _resolve_composition_refs(session, story, shot)
    if not refs:
        log.warning("镜头缺少可用参考资产，跳过融合图 shot_id=%s", shot.shot_id)
        return GenerateOutcome(asset_id=None, status="PENDING", attempts=0)

    ref_paths: list[str] = []
    ref_ids: list[int] = []
    for asset in refs:
        local = _ensure_local(session, asset)
        if local:
            ref_paths.append(local)
            ref_ids.append(asset.id)
    if not ref_paths:
        return GenerateOutcome(asset_id=None, status="PENDING", attempts=0)

    base_notes = [note] if note and note.strip() else []
    adapter = ImageAdapter()
    context = _composition_context(shot, scene_name, char_names)

    def render(prompt: str) -> bytes:
        return adapter.edit_image(prompt, ref_paths, settings.comp_size)

    return _generate_loop(
        session,
        story_id=story.id,
        asset_type="COMPOSITION",
        ref_type="shot",
        ref_id=shot.shot_id,
        prompt_builder=lambda repair_notes: build_composition_prompt(
            shot, scene_name, char_names, base_notes + repair_notes
        ),
        context=context,
        size=settings.comp_size,
        adapter=adapter,
        render=render,
        source_asset_ids=ref_ids,
        force=force,
    )


def generate_composition_assets(session: Session, story_id: int) -> dict:
    story = session.get(Story, story_id)
    if story is None:
        raise NotFound(f"故事不存在: {story_id}")
    summary: dict[str, str] = {}

    for shot in sorted(story.shots, key=lambda x: x.sequence):
        outcome = _build_composition(session, story=story, shot=shot)
        shot.status = outcome.status
        if out := outcome.asset_id:
            shot.current_asset_id = out
        session.commit()
        summary[shot.shot_id] = outcome.status

    story.status = "COMPOSITION_READY"
    session.commit()
    return summary


def regenerate_shot(session: Session, shot_id: int, note: str | None = None) -> GenerateOutcome:
    shot = session.get(Shot, shot_id)
    if shot is None:
        raise NotFound(f"镜头不存在: {shot_id}")
    story = session.get(Story, shot.story_id)
    outcome = _build_composition(session, story=story, shot=shot, note=note, force=True)
    shot.status = outcome.status
    if out := outcome.asset_id:
        shot.current_asset_id = out
    session.commit()
    return outcome


# ---------- 查询（开发页数据源）----------

def asset_image_url(asset: Asset) -> str | None:
    if asset.url:
        return asset.url
    if asset.file_path:
        try:
            rel = Path(asset.file_path).relative_to(settings.media_root)
            return f"/media/{rel.as_posix()}"
        except ValueError:
            return None
    return None


def get_asset(session: Session, asset_id: int) -> Asset:
    asset = session.get(Asset, asset_id)
    if asset is None:
        raise NotFound(f"资产不存在: {asset_id}")
    return asset


def list_versions(
    session: Session, story_id: int, asset_type: str, ref_type: str, ref_id: str
) -> list[Asset]:
    return (
        session.query(Asset)
        .filter(
            Asset.story_id == story_id,
            Asset.asset_type == asset_type,
            Asset.ref_type == ref_type,
            Asset.ref_id == ref_id,
        )
        .order_by(Asset.version.asc())
        .all()
    )


def apply_human_review(
    session: Session,
    asset_id: int,
    passed: bool,
    note: str | None = None,
) -> Asset:
    """人工审核结论：通过置 APPROVED，驳回置 REJECTED，并留一条 human 审核记录。"""
    asset = session.get(Asset, asset_id)
    if asset is None:
        raise NotFound(f"资产不存在: {asset_id}")
    note = (note or "").strip() or None
    asset.review_status = "APPROVED" if passed else "REJECTED"
    session.add(
        Review(
            asset_id=asset.id,
            version=asset.version,
            passed=passed,
            score=None,
            issues=[{"type": "HUMAN", "description": note}] if note else [],
            repair_suggestion=[note] if note else [],
            reviewer_model="human",
            raw_response={"source": "manual"},
        )
    )
    session.flush()
    return asset


def use_version(session: Session, asset_id: int) -> Asset:
    """人工在版本对比后选用某张历史版本作为当前资产（只动指针，不删不提版本）。"""
    asset = get_asset(session, asset_id)
    owner_type = {"CHARACTER": "character", "SCENE": "scene", "COMPOSITION": "shot"}.get(asset.asset_type)
    if owner_type != asset.ref_type:
        raise InvalidOutput(f"{asset.asset_type} 资产不支持设为当前版本")
    model = {"character": Character, "scene": Scene, "shot": Shot}[asset.ref_type]
    key = {"character": "char_id", "scene": "scene_id", "shot": "shot_id"}[asset.ref_type]
    obj = session.query(model).filter(model.story_id == asset.story_id, getattr(model, key) == asset.ref_id).first()
    if obj is None:
        raise NotFound(f"资产归属对象不存在: {asset.asset_type}/{asset.ref_id}")
    obj.current_asset_id = asset.id
    obj.status = "READY" if asset.review_status == "APPROVED" else asset.review_status
    session.commit()
    return asset


def latest_review(session: Session, asset_id: int) -> Review | None:
    return (
        session.query(Review)
        .filter(Review.asset_id == asset_id)
        .order_by(Review.id.desc())
        .first()
    )
