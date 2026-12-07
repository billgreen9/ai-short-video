"""画布领域服务（v5.4）：分镜组图片节点 + 开口说话视频节点 + 视觉参考依赖。

- 角色/场景图确认后进入画布：按分镜组自动建图片节点，自动挂参考图（角色定妆图 +
  场景底图），并用 LLM 预生成提示词（**不自动生图**，生成由人工点）。
- 依赖边 = 视觉参考依赖：下游节点生成时把上游**已采用**的图作为额外参考；
  上游未采用时只提示，`allow_missing_refs=true` 可确认后继续（提示不硬拦）。
- 图片节点上的「+」→ 说话镜头视频节点：配音就绪后把 {原图, 配音, 目标尺寸}
  推给数字人；裁剪/口型/回贴都在数字人侧完成，回调拿回整帧成片。
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..adapters.image import ImageAdapter
from ..adapters.llm import LlmAdapter
from ..common import stages
from ..common.errors import InvalidOutput, NotFound
from ..config import settings
from ..db.models import Asset, CanvasEdge, CanvasNode, Shot, Story, TalkTask
from ..prompts.image import ANIME_STYLE, WORLD_NOTE, build_composition_prompt
from . import groups, job_service, talk_service
from .asset_service import _ensure_local, _generate_loop, list_versions

log = logging.getLogger(__name__)

NODE_PROMPT_SYSTEM = (
    "You write image-generation prompts for a vertical 9:16 Japanese anime short-drama storyboard. "
    "Given structured shot facts (characters, scene, action, mood, dialogue context), output ONE "
    "English prompt paragraph for a FLUX reference-edit model that receives reference images "
    "(character portrait sheets, scene background plate, optionally an upstream adopted storyboard "
    "image). Requirements: exactly one character in frame; identity/hairstyle/outfit consistent with "
    "the portrait; scene lighting/color/perspective consistent with the background plate; anime cel "
    "shading, not photorealistic; if the shot has dialogue, the character's lips must be closed and "
    "relaxed (mouth is animated later); keep the character head and shoulders well inside the frame "
    "so a bust can be cropped for lip-sync. Output only the prompt text, no quotes, no explanations."
)

NODE_PROMPT_ZH_SYSTEM = (
    "You translate English image-generation prompts into concise, natural Chinese for human review. "
    "Keep character/scene/style/camera/lighting details; keep tokens like image 1, image 2 unchanged. "
    "Output only the translation, no quotes, no explanations."
)

_CJK = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")


def _node(session: Session, node_id: int) -> CanvasNode:
    node = session.get(CanvasNode, node_id)
    if node is None:
        raise NotFound(f"画布节点不存在: {node_id}")
    return node


def _story(session: Session, story_id: int) -> Story:
    story = session.get(Story, story_id)
    if story is None:
        raise NotFound(f"故事不存在: {story_id}")
    return story


def _shot(session: Session, shot_pk: int) -> Shot:
    shot = session.get(Shot, shot_pk)
    if shot is None:
        raise NotFound(f"镜头不存在: {shot_pk}")
    return shot


# ---------- 节点同步（进入画布阶段 / 合并分镜后）----------

def _layout(index: int) -> tuple[int, int]:
    """画布组格位：x 是文本节点槽，图片节点放在其右侧 320px。"""
    return 80 + (index % 4) * 680, 80 + (index // 4) * 640


def sync_canvas(session: Session, story: Story) -> dict[str, int]:
    """按当前分镜组补齐图片节点与场景依赖边（幂等；不重建已有节点/位置）。"""
    member_groups = groups.image_groups(story)
    existing = {
        n.node_key: n
        for n in session.execute(
            select(CanvasNode).where(CanvasNode.story_id == story.id, CanvasNode.kind == "IMAGE")
        ).scalars()
    }
    wanted: dict[str, list[Shot]] = {}
    created = updated = 0

    for idx, members in enumerate(member_groups):
        key = groups.image_node_key(members)
        wanted[key] = members
        node = existing.get(key)
        if node is None:
            x, y = _layout(idx)
            node = CanvasNode(
                story_id=story.id,
                node_key=key,
                kind="IMAGE",
                group_tag=groups.group_tag(members[0]),
                shot_id=members[0].id,
                x=x,
                y=y,
                status="PENDING",
            )
            session.add(node)
            created += 1
        elif node.shot_id != members[0].id or node.group_tag != groups.group_tag(members[0]):
            node.shot_id = members[0].id
            node.group_tag = groups.group_tag(members[0])
            updated += 1
    session.flush()

    # 组已不存在的旧图片节点：没有图才清掉（有图留档，避免误删人工成果）
    removed = 0
    stale_ids = []
    for key, node in existing.items():
        if key in wanted:
            continue
        if node.current_asset_id:
            continue
        stale_ids.append(node.id)
        session.delete(node)
        removed += 1
    if stale_ids:
        for edge in session.execute(
            select(CanvasEdge).where(
                CanvasEdge.story_id == story.id,
                (CanvasEdge.source_id.in_(stale_ids)) | (CanvasEdge.target_id.in_(stale_ids)),
            )
        ).scalars():
            session.delete(edge)
    session.flush()

    nodes = session.execute(
        select(CanvasNode).where(CanvasNode.story_id == story.id, CanvasNode.kind == "IMAGE")
    ).scalars().all()
    by_id = {n.id: n for n in nodes}

    # 视觉参考依赖：每个场景的第一组是锚点，同场景后续组依赖它（正反打背景一致）
    desired: set[tuple[int, int]] = set()
    by_scene: dict[str, list[tuple[int, CanvasNode]]] = {}
    for key, members in wanted.items():
        node = next((n for n in nodes if n.node_key == key), None)
        if node is None:
            continue
        scene_key = members[0].scene_id or f"__noseq{members[0].sequence}"
        by_scene.setdefault(scene_key, []).append((members[0].sequence, node))
    for scene_nodes in by_scene.values():
        scene_nodes.sort(key=lambda pair: pair[0])
        ordered = [node for _, node in scene_nodes]
        anchor = ordered[0]
        for target in ordered[1:]:
            desired.add((anchor.id, target.id))

    existing_edges = {
        (e.source_id, e.target_id): e
        for e in session.execute(
            select(CanvasEdge).where(CanvasEdge.story_id == story.id)
        ).scalars()
    }
    edge_added = edge_removed = 0
    for pair in desired:
        if pair[0] in by_id and pair[1] in by_id and pair not in existing_edges:
            session.add(CanvasEdge(story_id=story.id, source_id=pair[0], target_id=pair[1]))
            edge_added += 1
    for pair, edge in existing_edges.items():
        if pair not in desired:
            session.delete(edge)
            edge_removed += 1

    session.commit()
    return {"nodes_created": created, "nodes_updated": updated, "nodes_removed": removed,
            "edges_added": edge_added, "edges_removed": edge_removed}


# ---------- 提示词 ----------

def node_members(session: Session, story: Story, node: CanvasNode) -> list[Shot]:
    """图片节点对应的镜头成员（合并组整组；独立镜头只有自己）。"""
    if node.group_tag:
        members = [s for s in story.shots if (s.group_tag or "").strip() == node.group_tag]
        members.sort(key=lambda s: s.sequence)
        return members
    shot = session.get(Shot, node.shot_id) if node.shot_id else None
    return [shot] if shot else []


def _node_context(session: Session, story: Story, node: CanvasNode) -> dict[str, Any]:
    members = node_members(session, story, node)
    if not members:
        raise InvalidOutput(f"画布节点 {node.id} 没有关联镜头")
    rep = members[0]
    char_map = {c.char_id: c for c in story.characters}
    char_ids: list[str] = []
    for m in members:
        for cid in (m.characters or []):
            if cid and cid not in char_ids:
                char_ids.append(cid)
        if m.speaker_id and m.speaker_id not in char_ids:
            char_ids.append(m.speaker_id)
    char_names = [char_map[c].name or c for c in char_ids if c in char_map]
    scene = next((s for s in story.scenes if s.scene_id == rep.scene_id), None)
    scene_name = (scene.name or scene.scene_id) if scene else ""
    return {
        "members": members,
        "rep": rep,
        "char_ids": char_ids,
        "char_names": char_names,
        "scene": scene,
        "scene_name": scene_name,
    }


def _fallback_prompt(ctx: dict[str, Any]) -> str:
    return build_composition_prompt(ctx["rep"], ctx["scene_name"], ctx["char_names"])


def _llm_prompt(session: Session, story: Story, node: CanvasNode) -> str:
    ctx = _node_context(session, story, node)
    members = ctx["members"]
    shot_lines = []
    for m in members:
        shot_lines.append(
            f"- #{m.sequence} {m.shot_type}｜场景:{m.scene_id or ''}｜台词:{m.dialogue or '（无）'}"
            f"｜画面:{m.visual_description or ''}｜动作:{m.action or ''}"
            f"｜表情/情绪:{m.expression or ''}/{m.emotion or ''}｜构图:{m.composition or ''}"
        )
    upstream = []
    for edge in session.execute(
        select(CanvasEdge).where(CanvasEdge.story_id == story.id, CanvasEdge.target_id == node.id)
    ).scalars():
        src = session.get(CanvasNode, edge.source_id)
        if src is None:
            continue
        src_members = node_members(session, story, src)
        if src_members:
            upstream.append(f"#{src_members[0].sequence}")
    user = (
        f"分镜组：{node.group_tag or '独立镜头'}（共 {len(members)} 镜）\n"
        f"角色：{'、'.join(ctx['char_names']) or '无'}\n"
        f"场景：{ctx['scene_name'] or '未指定'}\n"
        f"镜头事实：\n" + "\n".join(shot_lines) + "\n"
        + (f"视觉参考上游分镜：{'、'.join(upstream)}\n" if upstream else "")
        + f"画风要求：{ANIME_STYLE}。{WORLD_NOTE}。竖屏 9:16，一图一人。"
    )
    text = LlmAdapter().chat(NODE_PROMPT_SYSTEM, user).strip().strip('"').strip()
    if not text:
        raise InvalidOutput("LLM 返回了空提示词")
    return text


def _llm_prompt_zh(text: str) -> str | None:
    """英文提示词入库时同步生成中文（失败返回 None，不阻断提示词生成）。"""
    if not (text or "").strip():
        return None
    if _CJK.search(text):
        return text.strip()
    try:
        zh = LlmAdapter().chat(NODE_PROMPT_ZH_SYSTEM, text).strip().strip('"').strip()
        return zh or None
    except Exception as exc:  # noqa: BLE001
        log.warning("画布提示词中译失败: %s", exc)
        return None


def regenerate_prompt(session: Session, node_id: int) -> dict:
    node = _node(session, node_id)
    if node.kind != "IMAGE":
        raise InvalidOutput("只有图片节点需要提示词")
    story = _story(session, node.story_id)
    try:
        node.prompt = _llm_prompt(session, story, node)
        node.error = None
    except Exception as exc:  # noqa: BLE001  LLM 失败退模板提示词，不阻断画布
        log.warning("画布提示词 LLM 失败 node=%s: %s", node.id, exc)
        node.prompt = _fallback_prompt(_node_context(session, story, node))
    node.prompt_zh = _llm_prompt_zh(node.prompt)
    node.status = "PENDING" if node.current_asset_id is None else node.status
    session.commit()
    try:
        push_prompt_to_editor(session, story, node)
    except Exception:  # noqa: BLE001  回写原画布失败不影响 pipeline 内提示词
        log.exception("提示词回写原画布失败 node=%s", node.id)
    return {"node_id": node.id, "prompt": node.prompt, "prompt_zh": node.prompt_zh}


def generate_missing_prompts(session: Session, story_id: int) -> dict:
    story = _story(session, story_id)
    generated = failed = 0
    nodes = session.execute(
        select(CanvasNode)
        .where(CanvasNode.story_id == story_id, CanvasNode.kind == "IMAGE")
        .order_by(CanvasNode.id)
    ).scalars().all()
    for node in nodes:
        if (node.prompt or "").strip():
            continue
        try:
            regenerate_prompt(session, node.id)
            generated += 1
        except Exception as exc:  # noqa: BLE001
            log.exception("画布提示词生成失败 node=%s", node.id)
            node.error = f"{type(exc).__name__}: {exc}"
            session.commit()
            failed += 1
    return {"story_id": story_id, "generated": generated, "failed": failed}


# ---------- 参考图 / 依赖 ----------

def node_refs(
    session: Session, story: Story, node: CanvasNode, include_upstream: bool = True
) -> tuple[list[Asset], list[str], list[str]]:
    """图片节点参考资产：角色定妆图 + 场景底图 + 上游已采用图；返回 (资产, 标签, 缺失上游)。"""
    ctx = _node_context(session, story, node)
    refs: list[Asset] = []
    labels: list[str] = []
    used: set[int] = set()

    char_map = {c.char_id: c for c in story.characters}
    for cid in ctx["char_ids"]:
        char = char_map.get(cid)
        if char is None or not char.current_asset_id:
            continue
        asset = session.get(Asset, char.current_asset_id)
        if asset is not None and asset.id not in used:
            refs.append(asset)
            labels.append(char.name or cid)
            used.add(asset.id)

    scene = ctx["scene"]
    if scene is not None and scene.current_asset_id:
        asset = session.get(Asset, scene.current_asset_id)
        if asset is not None and asset.id not in used:
            refs.append(asset)
            labels.append(scene.name or scene.scene_id)
            used.add(asset.id)

    missing: list[str] = []
    edges = [] if not include_upstream else session.execute(
        select(CanvasEdge).where(CanvasEdge.story_id == story.id, CanvasEdge.target_id == node.id)
    ).scalars()
    for edge in edges:
        src = session.get(CanvasNode, edge.source_id)
        if src is None:
            continue
        src_members = node_members(session, story, src)
        label = f"#{src_members[0].sequence}" if src_members else f"节点{src.id}"
        base = session.get(Asset, src.current_asset_id) if src.current_asset_id else None
        if base is None or base.review_status != "APPROVED":
            missing.append(label)
            continue
        if base.id not in used:
            refs.append(base)
            labels.append(f"参考{label}")
            used.add(base.id)

    return refs[:6], labels, missing


def generate_node_image(
    session: Session,
    node_id: int,
    note: str | None = None,
    allow_missing_refs: bool = False,
) -> dict:
    node = _node(session, node_id)
    if node.kind != "IMAGE":
        raise InvalidOutput("只有图片节点可以生成图片")
    story = _story(session, node.story_id)
    if not (node.prompt or "").strip():
        raise InvalidOutput("提示词还没生成好，先等提示词任务完成或手动重新生成")

    refs, _labels, missing = node_refs(session, story, node)
    if missing and not allow_missing_refs:
        raise InvalidOutput("上游分镜图片还未采用：" + "、".join(missing) + "（确认后可强制生成）")

    ref_paths: list[str] = []
    ref_ids: list[int] = []
    for asset in refs:
        local = _ensure_local(session, asset)
        if local:
            ref_paths.append(local)
            ref_ids.append(asset.id)
    if not ref_paths:
        raise InvalidOutput("没有可用的参考图（角色定妆图 / 场景底图），先回上一阶段确认")

    node.status = "RUNNING"
    node.error = None
    session.commit()

    adapter = ImageAdapter()
    base_notes = [note] if note and note.strip() else []
    prompt_text = node.prompt.strip()
    ctx = _node_context(session, story, node)

    def render(prompt: str) -> bytes:
        return adapter.edit_image(prompt, ref_paths, settings.comp_size)

    try:
        outcome = _generate_loop(
            session,
            story_id=story.id,
            asset_type="NODE",
            ref_type="node",
            ref_id=str(node.id),
            prompt_builder=lambda repair_notes: (
                prompt_text + (("\nRevision: " + "; ".join(base_notes + repair_notes))
                               if (base_notes or repair_notes) else "")
            ),
            context="；".join(p for p in [
                ctx["scene_name"],
                "、".join(ctx["char_names"]),
                ctx["rep"].visual_description,
                ctx["rep"].action,
            ] if p),
            size=settings.comp_size,
            adapter=adapter,
            render=render,
            source_asset_ids=ref_ids,
            force=True,
        )
    except Exception:
        node.status = "FAILED"
        node.error = "生成失败（详见任务队列错误）"
        session.commit()
        raise

    node.status = outcome.status
    node.error = None if outcome.status == "READY" else "生成完成但未通过审核"
    if outcome.asset_id:
        node.current_asset_id = outcome.asset_id
    session.commit()
    return {"node_id": node.id, "asset_id": outcome.asset_id, "status": outcome.status}


def adopt_node_asset(session: Session, node_id: int, asset_id: int) -> CanvasNode:
    node = _node(session, node_id)
    if node.kind != "IMAGE":
        raise InvalidOutput("只有图片节点有版本可采用")
    asset = session.get(Asset, asset_id)
    if asset is None or asset.ref_type != "node" or asset.ref_id != str(node.id):
        raise InvalidOutput("资产不属于这个画布节点")
    from .asset_service import apply_human_review

    apply_human_review(session, asset.id, True)
    node.current_asset_id = asset.id
    node.status = "READY"
    session.commit()
    return node


def node_versions(session: Session, node: CanvasNode) -> list[Asset]:
    return list_versions(session, node.story_id, "NODE", "node", str(node.id))


# ---------- 说话视频节点 ----------

def _image_node_for_shot(session: Session, story: Story, shot: Shot) -> CanvasNode | None:
    key = f"grp:{shot.group_tag.strip()}" if (shot.group_tag or "").strip() else f"shot:{shot.id}"
    return session.execute(
        select(CanvasNode).where(
            CanvasNode.story_id == story.id,
            CanvasNode.kind == "IMAGE",
            CanvasNode.node_key == key,
        )
    ).scalars().first()


def image_asset_for_shot(session: Session, shot: Shot) -> Asset | None:
    story = session.get(Story, shot.story_id)
    if story is None:
        return None
    node = _image_node_for_shot(session, story, shot)
    if node is None or not node.current_asset_id:
        return None
    return session.get(Asset, node.current_asset_id)


def latest_talk_task(session: Session, shot: Shot) -> TalkTask | None:
    return session.execute(
        select(TalkTask).where(TalkTask.shot_id == shot.id).order_by(TalkTask.id.desc()).limit(1)
    ).scalars().first()


def create_video_node(session: Session, image_node_id: int, shot_pk: int) -> CanvasNode:
    image_node = _node(session, image_node_id)
    if image_node.kind != "IMAGE":
        raise InvalidOutput("只有图片节点可以创建说话视频节点")
    story = _story(session, image_node.story_id)
    shot = _shot(session, shot_pk)
    if shot.story_id != story.id:
        raise InvalidOutput("镜头不属于这个故事")
    if not (shot.dialogue or "").strip():
        raise InvalidOutput(f"镜头 {shot.shot_id} 没有台词，不需要口型视频")
    if shot not in node_members(session, story, image_node):
        raise InvalidOutput("这个镜头不属于该图片节点的分镜组")

    image_asset = session.get(Asset, image_node.current_asset_id) if image_node.current_asset_id else None
    if image_asset is None or image_asset.review_status != "APPROVED":
        raise InvalidOutput("先采用这张分镜图片，再创建说话视频")

    key = f"talk:{shot.id}"
    node = session.execute(
        select(CanvasNode).where(
            CanvasNode.story_id == story.id, CanvasNode.node_key == key
        )
    ).scalars().first()
    if node is None:
        # 视频节点统一放图片区下方独立一栏，避免和图片节点重叠
        images = session.execute(
            select(CanvasNode).where(
                CanvasNode.story_id == story.id, CanvasNode.kind == "IMAGE"
            )
        ).scalars().all()
        videos = session.execute(
            select(CanvasNode).where(
                CanvasNode.story_id == story.id, CanvasNode.kind == "VIDEO"
            )
        ).scalars().all()
        lane_y = (max((n.y for n in images), default=0)) + 640
        idx = len(videos)
        node = CanvasNode(
            story_id=story.id,
            node_key=key,
            kind="VIDEO",
            group_tag=image_node.group_tag,
            shot_id=shot.id,
            x=80 + (idx % 4) * 340,
            y=lane_y + (idx // 4) * 640,
            status="QUEUED",
        )
        session.add(node)
        session.flush()

    job_service.enqueue(
        session, story.id, "TALK", group=stages.GROUP_VIDEO,
        ref_type="node", ref_id=str(node.id), manual=True,
    )
    session.commit()
    return node


def submit_talk(session: Session, node_id: int) -> dict:
    """视频节点处理：确保配音 → 推数字人（幂等复用任务号）。"""
    node = _node(session, node_id)
    if node.kind != "VIDEO" or node.shot_id is None:
        raise InvalidOutput("不是说话视频节点")
    shot = _shot(session, node.shot_id)
    story = _story(session, node.story_id)

    image_asset = image_asset_for_shot(session, shot)
    if image_asset is None or image_asset.review_status != "APPROVED":
        raise InvalidOutput(f"镜头 {shot.shot_id} 所在分镜图片还没采用")

    if not (shot.audio_url or "").strip():
        from ..adapters.tts import TtsAdapter
        from . import audio_service

        audio_service._produce_shot_audio(
            session, story=story, shot=shot, adapter=TtsAdapter(), force=False
        )
        if not (shot.audio_url or "").strip():
            node.status = "FAILED"
            node.error = "配音生成失败，先检查 TTS 代理"
            session.commit()
            raise InvalidOutput("配音生成失败，先检查 TTS 代理")

    task = talk_service.submit_task(
        session, shot=shot, image_asset=image_asset, spec=settings.video_target
    )
    node.status = task.status
    node.error = task.error
    session.commit()
    return {"node_id": node.id, "task_no": task.task_no, "status": task.status}


def delete_video_node(session: Session, node_id: int) -> dict:
    node = _node(session, node_id)
    if node.kind != "VIDEO":
        raise InvalidOutput("图片节点由分镜组自动维护，不能删除")
    session.delete(node)
    session.commit()
    return {"deleted": node_id}


def clear_failed_video_nodes(session: Session, story: Story) -> int:
    """重拆/合并分镜后，清掉不再对应说话镜头的视频节点（成片已入库的不动）。"""
    speaking = {s.id for s in story.shots if (s.dialogue or "").strip()}
    removed = 0
    for node in session.execute(
        select(CanvasNode).where(CanvasNode.story_id == story.id, CanvasNode.kind == "VIDEO")
    ).scalars():
        if node.shot_id not in speaking:
            session.delete(node)
            removed += 1
    session.commit()
    return removed


# ---------- 原画布（editor / sv_graph）对接 ----------
#
# 每个故事一张原画布：进入 CANVAS 阶段自动创建 sv_graph，并把分镜组节点种进去
# （提示词 + 角色/场景参考图 + 位置）。生成/选版/删版本都在原画布独立窗口完成；
# pipeline 只做两件事：把新节点补进去、把用户选中的成功版本回流为采用图。

_EDITOR_916_SIZES = ("144x256", "270x480", "360x640", "480x854", "540x960", "720x1280", "1080x1920")


def _editor_gid(story: Story) -> int | None:
    try:
        gid = int((story.config or {}).get("canvas_graph_id") or 0)
    except (TypeError, ValueError):
        return None
    return gid or None


def _editor_node_id(node: CanvasNode) -> str:
    return f"pl-{node.id}"


def _editor_graph_row(session: Session, gid: int) -> dict[str, Any] | None:
    row = session.execute(
        text("SELECT id, title, graph_json, revision FROM sv_graph WHERE id = :gid AND deleted_at IS NULL"),
        {"gid": gid},
    ).mappings().first()
    return dict(row) if row else None


def _write_editor_graph(session: Session, gid: int, graph: dict[str, Any]) -> None:
    session.execute(
        text("UPDATE sv_graph SET graph_json = CAST(:g AS jsonb), updated_at = now() WHERE id = :gid"),
        {"g": json.dumps(graph, ensure_ascii=False), "gid": gid},
    )
    session.flush()


def _editor_seed_size() -> str:
    target = (settings.video_target or "").strip().lower()
    return target if target in _EDITOR_916_SIZES else "360x640"


_SHOT_TYPE_ZH = {"SPEAKING": "对白", "REACTION": "反应", "ACTION": "动作"}


def _storyboard_text(session: Session, story: Story, node: CanvasNode) -> str:
    """分镜文本节点内容：按镜头列出类型/台词/画面/表情等。"""
    members = node_members(session, story, node)
    char_map = {c.char_id: (c.name or c.char_id) for c in story.characters}
    lines: list[str] = []
    for idx, m in enumerate(members, 1):
        head = f"{idx}. " if len(members) > 1 else ""
        head += _SHOT_TYPE_ZH.get((m.shot_type or "").upper(), m.shot_type or "镜头")
        dialogue = (m.dialogue or "").strip()
        if dialogue:
            speaker = char_map.get(m.speaker_id or "", "")
            head += f"｜{speaker}：{dialogue}" if speaker else f"｜{dialogue}"
        lines.append(head)
        visual = (m.visual_description or m.action or "").strip()
        if visual:
            lines.append(f"画面：{visual}")
        extras = []
        if (m.expression or "").strip():
            extras.append(f"表情：{m.expression.strip()}")
        if (m.emotion or "").strip():
            extras.append(f"情绪：{m.emotion.strip()}")
        if (m.camera_motion or "").strip():
            extras.append(f"运镜：{m.camera_motion.strip()}")
        if extras:
            lines.append("｜".join(extras))
    return "\n".join(lines)


def _editor_seed_title(node: CanvasNode, members: list[Shot]) -> str:
    first = members[0] if members else None
    return node.group_tag or (f"镜头 #{first.sequence}" if first else f"节点 {node.id}")


def _editor_text_id(node: CanvasNode) -> str:
    return f"txt-{node.id}"


def _editor_text_edge(node: CanvasNode) -> dict[str, str]:
    return {
        "id": f"e-{_editor_text_id(node)}",
        "source": _editor_text_id(node),
        "sourcePort": "text",
        "target": _editor_node_id(node),
        "targetPort": "in",
    }


def _editor_node_seed(
    session: Session, story: Story, node: CanvasNode, pos: dict[str, Any]
) -> dict[str, Any]:
    members = node_members(session, story, node)
    refs, _labels, _missing = node_refs(session, story, node, include_upstream=False)
    ref_urls: list[str] = []
    for asset in refs:
        if asset.url and asset.url.startswith("http") and asset.url not in ref_urls:
            ref_urls.append(asset.url)
    data: dict[str, Any] = {
        "title": _editor_seed_title(node, members),
        "prompt": (node.prompt or "").strip(),
        "params": {"model": "flux", "ratio": "9:16", "size": _editor_seed_size()},
        "refUrls": ref_urls,
    }
    if (node.prompt_zh or "").strip():
        data["promptZh"] = node.prompt_zh.strip()
        data["promptZhSynced"] = node.prompt_zh.strip()
    return {
        "id": _editor_node_id(node),
        "type": "image_gen",
        "position": pos,
        "data": data,
    }


def _editor_text_seed(
    session: Session, story: Story, node: CanvasNode, pos: dict[str, Any]
) -> dict[str, Any]:
    members = node_members(session, story, node)
    return {
        "id": _editor_text_id(node),
        "type": "text",
        "position": pos,
        "data": {
            "title": _editor_seed_title(node, members),
            "prompt": _storyboard_text(session, story, node),
            "params": {},
        },
    }


def ensure_editor_canvas(session: Session, story: Story) -> int | None:
    """确保故事有一张原画布，并按分镜组补种「文本 + 图片 + 连线」（只补不覆盖，幂等）。"""
    gid = _editor_gid(story)
    row = _editor_graph_row(session, gid) if gid else None
    if story.stage != "CANVAS":
        return gid
    if row is None:
        title = ((story.title or "").strip() or f"故事 #{story.id}") + " · 画布"
        gid = int(session.execute(
            text("INSERT INTO sv_graph (title) VALUES (:t) RETURNING id"), {"t": title}
        ).scalar_one())
        story.config = {**(story.config or {}), "canvas_graph_id": gid}
        session.flush()
        row = _editor_graph_row(session, gid)
    if row is None:
        return gid

    graph = dict(row["graph_json"] or {})
    nodes = list(graph.get("nodes") or [])
    edges = list(graph.get("edges") or [])
    by_id = {n.get("id"): n for n in nodes}
    edge_ids = {e.get("id") for e in edges}
    image_nodes = session.execute(
        select(CanvasNode)
        .where(CanvasNode.story_id == story.id, CanvasNode.kind == "IMAGE")
        .order_by(CanvasNode.id)
    ).scalars().all()

    changed = False
    for idx, node in enumerate(image_nodes):
        # 图片点位 = 文本槽右侧 320；旧布局（340 间距）的未动节点右移让位
        text_pos = {"x": 80 + (idx % 4) * 680, "y": 80 + (idx // 4) * 640}
        image_pos = {"x": text_pos["x"] + 320, "y": text_pos["y"]}
        gnode = by_id.get(_editor_node_id(node))
        if gnode is None:
            gnode = _editor_node_seed(session, story, node, image_pos)
            nodes.append(gnode)
            by_id[gnode["id"]] = gnode
            changed = True
        else:
            cur = gnode.get("position") or {}
            old_x = 80 + (idx % 4) * 340
            if cur.get("x") == old_x and cur.get("y") == text_pos["y"]:
                gnode["position"] = image_pos
                cur = image_pos
                changed = True
            image_pos = {"x": cur.get("x", image_pos["x"]), "y": cur.get("y", image_pos["y"])}
        text_id = _editor_text_id(node)
        if text_id not in by_id:
            gtext = _editor_text_seed(
                session, story, node,
                {"x": image_pos["x"] - 320, "y": image_pos["y"]},
            )
            nodes.append(gtext)
            by_id[text_id] = gtext
            changed = True
        edge = _editor_text_edge(node)
        if edge["id"] not in edge_ids:
            edges.append(edge)
            edge_ids.add(edge["id"])
            changed = True

    if changed:
        graph.update({
            "version": graph.get("version") or 1,
            "viewport": graph.get("viewport") or {"x": 0, "y": 0, "zoom": 1},
            "nodes": nodes,
            "edges": edges,
        })
        _write_editor_graph(session, gid, graph)
    session.commit()
    return gid


def editor_meta(story: Story) -> dict[str, Any]:
    gid = _editor_gid(story)
    return {
        "graph_id": gid,
        "url": f"{settings.editor_base_url}/editor/#/g/{gid}" if gid else None,
    }


def sync_editor_title(session: Session, story: Story) -> None:
    gid = _editor_gid(story)
    if not gid:
        return
    title = ((story.title or "").strip() or f"故事 #{story.id}") + " · 画布"
    session.execute(
        text("UPDATE sv_graph SET title = :t, updated_at = now() WHERE id = :gid"),
        {"t": title, "gid": gid},
    )
    session.flush()


def push_prompt_to_editor(session: Session, story: Story, node: CanvasNode) -> None:
    """NODE_PROMPT 完成后回写原画布节点（仅画布从未被编辑器保存过时生效）。"""
    gid = _editor_gid(story)
    if not gid or node.kind != "IMAGE" or not (node.prompt or "").strip():
        return
    row = _editor_graph_row(session, gid)
    if row is None or int(row["revision"] or 1) > 1:
        return  # 编辑器已保存过，提示词以画布为准
    graph = dict(row["graph_json"] or {})
    nodes = list(graph.get("nodes") or [])
    key = _editor_node_id(node)
    target = next((n for n in nodes if n.get("id") == key), None)
    if target is None:
        return
    data = dict(target.get("data") or {})
    if (data.get("prompt") or "").strip():
        return
    data["prompt"] = node.prompt.strip()
    if (node.prompt_zh or "").strip():
        data["promptZh"] = node.prompt_zh.strip()
        data["promptZhSynced"] = node.prompt_zh.strip()
    target["data"] = data
    graph["nodes"] = nodes
    _write_editor_graph(session, gid, graph)
    session.commit()


def pull_editor_images(session: Session, story: Story) -> dict[str, int]:
    """把原画布每个节点选中（未选则最新）的成功版本回流为 pipeline 采用图（幂等）。"""
    result = {"imported": 0, "adopted": 0}
    gid = _editor_gid(story)
    if not gid:
        return result
    row = _editor_graph_row(session, gid)
    if row is None:
        return result
    graph = row["graph_json"] or {}
    by_key = {n.get("id"): n for n in graph.get("nodes") or []}
    nodes = list(session.execute(
        select(CanvasNode)
        .where(CanvasNode.story_id == story.id, CanvasNode.kind == "IMAGE")
        .order_by(CanvasNode.id)
    ).scalars())
    if not nodes:
        return result

    runs = session.execute(text(
        """
        SELECT DISTINCT ON (node_id) id, node_id, output, prompt, provider
        FROM sv_node_run
        WHERE graph_id = :gid AND status = 'succeeded' AND output IS NOT NULL
        ORDER BY node_id, id DESC
        """
    ), {"gid": gid}).mappings().all()
    latest = {r["node_id"]: r for r in runs}

    for node in nodes:
        key = _editor_node_id(node)
        gnode = by_key.get(key)
        if gnode is None:
            continue
        data = gnode.get("data") or {}
        prompt = (data.get("prompt") or "").strip()
        if prompt and prompt != (node.prompt or "").strip():
            node.prompt = prompt
        prompt_zh = (data.get("promptZh") or "").strip()
        if prompt_zh and prompt_zh != (node.prompt_zh or "").strip():
            node.prompt_zh = prompt_zh

        run = None
        selected = data.get("selectedRunId")
        if isinstance(selected, int) and not isinstance(selected, bool):
            run = session.execute(text(
                "SELECT id, node_id, output, prompt, provider FROM sv_node_run "
                "WHERE id = :rid AND graph_id = :gid AND node_id = :nid AND status = 'succeeded'"
            ), {"rid": selected, "gid": gid, "nid": key}).mappings().first()
        if run is None:
            run = latest.get(key)
        if run is None:
            continue
        output = run["output"] if isinstance(run["output"], dict) else {}
        url = output.get("url")
        if not url:
            continue

        run_id = int(run["id"])
        existing = list(session.execute(
            select(Asset).where(
                Asset.story_id == story.id,
                Asset.asset_type == "NODE",
                Asset.ref_type == "node",
                Asset.ref_id == str(node.id),
            ).order_by(Asset.id)
        ).scalars())
        asset = next(
            (a for a in existing if int((a.model_params or {}).get("editor_run_id") or 0) == run_id),
            None,
        )
        if asset is None:
            asset = Asset(
                story_id=story.id,
                asset_type="NODE",
                ref_type="node",
                ref_id=str(node.id),
                version=max(((a.version or 0) for a in existing), default=0) + 1,
                url=url,
                prompt=run["prompt"] or node.prompt or None,
                model_name=run["provider"] or "editor",
                model_params={
                    "source": "editor",
                    "editor_graph_id": gid,
                    "editor_node_id": key,
                    "editor_run_id": run_id,
                    "width": output.get("width"),
                    "height": output.get("height"),
                },
                review_status="APPROVED",
            )
            session.add(asset)
            session.flush()
            result["imported"] += 1
        if node.current_asset_id != asset.id:
            node.current_asset_id = asset.id
            result["adopted"] += 1
        node.status = "READY"
        node.error = None
    session.commit()
    return result
