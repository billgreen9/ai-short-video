"""分镜生成（v5.7）：单镜头多参考图融合出图 + 主图制 + 说话视频提交。

- 组概念下线：每镜头独立出图；「主图」即 Shot.current_asset_id，可人工换成
  本镜头任意版本或复用其他分镜的主图（多镜头指向同一 asset 即共享）；
- 参考图默认 = 镜头角色定妆图 + 场景空镜图；人工编辑后存显式列表，
  也可从其他分镜已生成的分镜图里挑；
- 图与提示词不做自动生成：英文提示词为空时直接报错，先写提示词再出图。
"""
from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from ..adapters.image import ImageAdapter
from ..common.errors import InvalidOutput, NotFound
from ..config import settings
from ..db.models import Asset, Shot, Story
from . import prompt_service, talk_service
from .asset_service import _ensure_local, _generate_loop

log = logging.getLogger(__name__)

REF_KINDS = ("character", "scene", "shot")


def _shot(session: Session, shot_pk: int) -> Shot:
    shot = session.get(Shot, shot_pk)
    if shot is None:
        raise NotFound(f"镜头不存在: {shot_pk}")
    return shot


def _story(session: Session, story_id: int) -> Story:
    story = session.get(Story, story_id)
    if story is None:
        raise NotFound(f"故事不存在: {story_id}")
    return story


def _shot_by_business_id(story: Story, shot_id: str) -> Shot | None:
    return next((s for s in story.shots if s.shot_id == shot_id), None)


def ref_kind_label(session: Session, story: Story, asset: Asset) -> tuple[str, str]:
    """参考资产的展示分类与标签：角色 / 场景 / 分镜 #N。"""
    if asset.asset_type == "CHARACTER":
        char = next((c for c in story.characters if c.char_id == asset.ref_id), None)
        return "character", (char.name or char.char_id) if char else asset.ref_id
    if asset.asset_type == "SCENE":
        scene = next((s for s in story.scenes if s.scene_id == asset.ref_id), None)
        return "scene", (scene.name or scene.scene_id) if scene else asset.ref_id
    owner = _shot_by_business_id(story, asset.ref_id)
    seq = owner.sequence if owner else 0
    return "shot", f"#{seq} 主图" if seq else f"{asset.ref_id} 分镜图"


def default_ref_assets(session: Session, story: Story, shot: Shot) -> list[Asset]:
    """默认参考图：镜头角色定妆图（当前采用版本）+ 场景空镜图（当前采用版本）。"""
    char_ids: list[str] = []
    for cid in (shot.characters or []) + [shot.speaker_id]:
        if cid and cid not in char_ids:
            char_ids.append(cid)
    refs: list[Asset] = []
    for cid in char_ids:
        char = next((c for c in story.characters if c.char_id == cid), None)
        asset = session.get(Asset, char.current_asset_id) if char and char.current_asset_id else None
        if asset is not None:
            refs.append(asset)
    scene = next((s for s in story.scenes if s.scene_id == shot.scene_id), None)
    asset = session.get(Asset, scene.current_asset_id) if scene and scene.current_asset_id else None
    if asset is not None:
        refs.append(asset)
    return refs


def effective_ref_assets(session: Session, story: Story, shot: Shot) -> list[Asset]:
    """人工编辑过就用显式列表，否则动态默认（角色+场景当前资产）。"""
    data = dict(shot.reference_refs or {})
    if data.get("customized"):
        refs: list[Asset] = []
        for item in data.get("items") or []:
            try:
                asset_id = int(item.get("asset_id"))
            except (TypeError, ValueError):
                continue
            asset = session.get(Asset, asset_id)
            if asset is not None and asset.story_id == story.id:
                refs.append(asset)
        return refs
    return default_ref_assets(session, story, shot)


def effective_ref_items(session: Session, story: Story, shot: Shot) -> list[dict]:
    items: list[dict] = []
    for asset in effective_ref_assets(session, story, shot):
        kind, label = ref_kind_label(session, story, asset)
        items.append({"asset_id": asset.id, "kind": kind, "label": label, "version": asset.version})
    return items


def save_shot_refs(session: Session, shot_pk: int, asset_ids: list[int]) -> dict:
    """保存人工挑选的参考图（有序、去重）；空列表等同恢复默认。"""
    shot = _shot(session, shot_pk)
    story = _story(session, shot.story_id)
    if not asset_ids:
        shot.reference_refs = {}
        session.commit()
        return {"shot_id": shot.shot_id, "customized": False, "items": []}
    seen: list[int] = []
    items: list[dict] = []
    for asset_id in asset_ids:
        if asset_id in seen:
            continue
        asset = session.get(Asset, asset_id)
        if asset is None or asset.story_id != story.id or asset.asset_type not in ("CHARACTER", "SCENE", "BOARD"):
            raise InvalidOutput(f"参考图不可用: asset {asset_id}")
        seen.append(asset_id)
        kind, label = ref_kind_label(session, story, asset)
        items.append({"asset_id": asset.id, "kind": kind, "label": label})
    shot.reference_refs = {"customized": True, "items": items}
    session.commit()
    return {"shot_id": shot.shot_id, "customized": True, "items": items}


def reset_shot_refs(session: Session, shot_pk: int) -> dict:
    shot = _shot(session, shot_pk)
    shot.reference_refs = {}
    session.commit()
    return {"shot_id": shot.shot_id, "customized": False, "items": []}


def ref_candidates(session: Session, shot_pk: int) -> dict:
    """参考图弹窗候选：角色图 / 场景图 / 其他分镜已生成的图（带分镜号）。"""
    shot = _shot(session, shot_pk)
    story = _story(session, shot.story_id)

    characters: list[dict] = []
    for char in story.characters:
        asset = session.get(Asset, char.current_asset_id) if char.current_asset_id else None
        if asset is None:
            continue
        characters.append({
            "asset_id": asset.id, "kind": "character", "label": char.name or char.char_id,
            "caption": f"{char.name or char.char_id} · 定妆图 v{asset.version}",
        })
    scenes: list[dict] = []
    for scene in story.scenes:
        asset = session.get(Asset, scene.current_asset_id) if scene.current_asset_id else None
        if asset is None:
            continue
        scenes.append({
            "asset_id": asset.id, "kind": "scene", "label": scene.name or scene.scene_id,
            "caption": f"{scene.name or scene.scene_id} · 空镜 v{asset.version}",
        })
    shot_cells: list[dict] = []
    for other in sorted(story.shots, key=lambda x: x.sequence):
        if other.shot_id == shot.shot_id or other.abandoned:
            continue
        for asset in session.query(Asset).filter(
            Asset.story_id == story.id,
            Asset.asset_type == "BOARD",
            Asset.ref_type == "shot",
            Asset.ref_id == other.shot_id,
        ).order_by(Asset.version.asc()).all():
            is_main = asset.id == other.current_asset_id
            shot_cells.append({
                "asset_id": asset.id, "kind": "shot",
                "label": f"#{other.sequence} 主图" if is_main else f"#{other.sequence} v{asset.version}",
                "caption": f"#{other.sequence} · v{asset.version}" + (" · 主图" if is_main else ""),
                "source_shot_id": other.shot_id,
                "sequence": other.sequence,
                "is_main": is_main,
            })
    return {
        "shot_id": shot.shot_id,
        "customized": bool((shot.reference_refs or {}).get("customized")),
        "selected": [it["asset_id"] for it in effective_ref_items(session, story, shot)],
        "characters": characters,
        "scenes": scenes,
        "shots": shot_cells,
    }


def main_candidates(session: Session, shot_pk: int) -> dict:
    """主图弹窗候选：本镜头已生成的图（全部版本）+ 其他分镜的主图（可共享）。"""
    shot = _shot(session, shot_pk)
    story = _story(session, shot.story_id)
    own = session.query(Asset).filter(
        Asset.story_id == story.id, Asset.asset_type == "BOARD",
        Asset.ref_type == "shot", Asset.ref_id == shot.shot_id,
    ).order_by(Asset.version.asc()).all()
    own_cells = [{
        "asset_id": a.id, "version": a.version,
        "caption": f"#{shot.sequence} · v{a.version}",
        "is_current": a.id == shot.current_asset_id,
    } for a in own]
    others: list[dict] = []
    for other in sorted(story.shots, key=lambda x: x.sequence):
        if other.shot_id == shot.shot_id or other.abandoned or not other.current_asset_id:
            continue
        asset = session.get(Asset, other.current_asset_id)
        if asset is None or asset.asset_type != "BOARD":
            continue
        usage = session.query(Shot.id).filter(
            Shot.story_id == story.id, Shot.current_asset_id == asset.id
        ).count()
        others.append({
            "asset_id": asset.id, "version": asset.version,
            "source_shot_id": other.shot_id, "sequence": other.sequence,
            "caption": f"#{other.sequence} 主图 v{asset.version}",
            "shared": usage > 1,
            "is_current": asset.id == shot.current_asset_id,
        })
    return {"shot_id": shot.shot_id, "current": shot.current_asset_id, "own": own_cells, "others": others}


def set_main_image(session: Session, shot_pk: int, asset_id: int) -> dict:
    """人工选定主图：只动指针；复用其他分镜的图即共享（同一 asset 多镜头指向）。"""
    shot = _shot(session, shot_pk)
    asset = session.get(Asset, asset_id)
    if asset is None or asset.story_id != shot.story_id:
        raise NotFound(f"分镜图不存在: {asset_id}")
    if asset.asset_type != "BOARD":
        raise InvalidOutput("只能把分镜图设为主图")
    shot.current_asset_id = asset.id
    shot.status = "READY"
    if asset.review_status != "APPROVED":
        asset.review_status = "APPROVED"  # 人工选定即视为通过
    session.commit()
    return {"shot_id": shot.shot_id, "asset_id": asset.id}


def set_abandoned(session: Session, shot_pk: int, abandoned: bool) -> dict:
    """放弃 / 恢复制作：放弃镜头不参与配音、说话视频与成片。"""
    shot = _shot(session, shot_pk)
    shot.abandoned = bool(abandoned)
    session.commit()
    return {"shot_id": shot.shot_id, "abandoned": shot.abandoned}


def generate_board(session: Session, shot_pk: int, note: str | None = None, force: bool = True) -> dict:
    """按当前参考图 + 英文提示词出这个镜头的新图；成功后自动成为主图。"""
    shot = _shot(session, shot_pk)
    if shot.abandoned:
        raise InvalidOutput(f"镜头 {shot.shot_id} 已放弃制作，先恢复制作再生成")
    story = _story(session, shot.story_id)

    refs = effective_ref_assets(session, story, shot)
    if not refs:
        raise InvalidOutput("参考图为空：先添加角色图 / 场景图 / 其他分镜图")
    ref_paths: list[str] = []
    ref_ids: list[int] = []
    labels: list[str] = []
    for asset in refs:
        local = _ensure_local(session, asset)
        if local:
            ref_paths.append(local)
            ref_ids.append(asset.id)
            labels.append(ref_kind_label(session, story, asset)[1])
    if not ref_paths:
        raise InvalidOutput("参考图本地文件缺失，回角色图 / 场景图阶段重新生成")

    base_en = str((shot.image_prompt or {}).get("en") or "").strip()
    if not base_en:
        raise InvalidOutput(f"镜头 {shot.shot_id} 还没有英文提示词：先点「提示词」编写并保存，再生成图")

    base_notes = [note] if note and note.strip() else []
    adapter = ImageAdapter()

    def render(prompt: str) -> bytes:
        return adapter.edit_image(prompt, ref_paths, settings.comp_size)

    context = "；".join(p for p in [
        "、".join(labels),
        shot.scene_id or "",
        shot.visual_description,
        shot.action,
    ] if p)

    outcome = _generate_loop(
        session,
        story_id=story.id,
        asset_type="BOARD",
        ref_type="shot",
        ref_id=shot.shot_id,
        prompt_builder=lambda repair_notes: prompt_service.with_revision(base_en, base_notes + repair_notes),
        context=context,
        size=settings.comp_size,
        adapter=adapter,
        render=render,
        source_asset_ids=ref_ids,
        force=force,
    )

    shot.status = outcome.status
    if outcome.asset_id:
        shot.current_asset_id = outcome.asset_id
    session.commit()
    return {
        "shot_id": shot.shot_id,
        "asset_id": outcome.asset_id,
        "status": outcome.status,
        "attempts": outcome.attempts,
    }


def generate_missing_boards(session: Session, story_id: int) -> dict:
    """补齐没有主图的镜头（人工在页面触发生成；已放弃镜头跳过）。"""
    story = _story(session, story_id)
    generated = reused = failed = 0
    errors: list[str] = []
    for shot in sorted(story.shots, key=lambda x: x.sequence):
        if shot.abandoned:
            continue
        if shot.current_asset_id:
            reused += 1
            continue
        try:
            generate_board(session, shot.id, force=False)
            generated += 1
        except Exception as exc:  # noqa: BLE001  单镜头失败不拖垮整批，回队列人工重试
            log.exception("分镜图生成失败 shot=%s", shot.shot_id)
            failed += 1
            errors.append(f"#{shot.sequence} {type(exc).__name__}: {exc}")
    session.commit()
    return {"story_id": story_id, "generated": generated, "reused": reused, "failed": failed, "errors": errors[:6]}


def submit_shot_talk(session: Session, shot_pk: int) -> dict:
    """以镜头主图 + 配音推数字人；同镜头同一任务号，重试即重新提交。"""
    shot = _shot(session, shot_pk)
    story = _story(session, shot.story_id)
    if shot.abandoned:
        raise InvalidOutput(f"镜头 {shot.shot_id} 已放弃制作，不合成说话视频")
    if not (shot.dialogue or "").strip():
        raise InvalidOutput(f"镜头 {shot.shot_id} 没有台词，不需要说话视频")
    image_asset = session.get(Asset, shot.current_asset_id) if shot.current_asset_id else None
    if image_asset is None:
        raise InvalidOutput(f"镜头 {shot.shot_id} 还没有主图，先选主图再合成说话视频")

    if not (shot.audio_url or "").strip():
        from ..adapters.tts import TtsAdapter
        from . import audio_service

        audio_service._produce_shot_audio(
            session, story=story, shot=shot, adapter=TtsAdapter(), force=False
        )
        if not (shot.audio_url or "").strip():
            raise InvalidOutput("配音生成失败，先检查 TTS 代理（video-cutter :8026）")

    task = talk_service.submit_task(
        session, shot=shot, image_asset=image_asset, spec=settings.video_target
    )
    return talk_service.talk_view(session, task)
