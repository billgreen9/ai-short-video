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
from ..adapters.storage import local_asset_path, upload_file
from ..common.errors import NotFound
from ..config import settings
from ..db.models import Asset, Character, Review, Scene, Story
from ..prompts.image import build_character_prompt, build_scene_prompt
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
) -> Asset:
    path = local_asset_path(story_id, asset_type, ref_id, version, "portrait.png" if asset_type == "CHARACTER" else "background.png")
    with open(path, "wb") as fh:
        fh.write(image_bytes)

    url: str | None = None
    size: int | None = None
    try:
        uploaded = upload_file(path)
        url = uploaded.url
        size = uploaded.size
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
        model_params={"size": settings.char_size if asset_type == "CHARACTER" else settings.scene_size},
        source_asset_ids=[],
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
) -> GenerateOutcome:
    max_attempts = settings.review_max_retries + 1
    repair_notes: list[str] = []
    last_result: ReviewResult | None = None
    last_asset: Asset | None = None

    for attempt in range(1, max_attempts + 1):
        version = _next_version(session, story_id, asset_type, ref_type, ref_id)
        prompt = prompt_builder(repair_notes=repair_notes)
        runner.acquire_group(ToolGroup.IMAGE)
        try:
            image_bytes = adapter.text_to_image(prompt, size)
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
    )
    scene.status = outcome.status
    if out := outcome.asset_id:
        scene.current_asset_id = out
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


def latest_review(session: Session, asset_id: int) -> Review | None:
    return (
        session.query(Review)
        .filter(Review.asset_id == asset_id)
        .order_by(Review.id.desc())
        .first()
    )
