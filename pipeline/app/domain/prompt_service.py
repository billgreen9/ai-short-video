"""提示词三层：元提示词(meta) → 中/英提示词(zh/en) → 图片。

- meta 是「写提示词的提示词」，用户可改，LLM 生成 zh/en 时作为补充要求拼接；
- en 是真正喂给 FLUX 的提示词，zh 供人工审阅；三层全部落库，任一层可改完再重出图；
- LLM 不可用时退化为 prompts/image.py 的模板提示词（英文），流程不中断。
"""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

from ..adapters.llm import LlmAdapter
from ..common.errors import ModelError
from ..db.models import Asset, Character, Scene, Shot, Story
from ..prompts.image import (
    ANIME_STYLE,
    WORLD_NOTE,
    build_character_prompt,
    build_composition_prompt,
    build_scene_prompt,
)

log = logging.getLogger(__name__)

DEFAULT_META = {
    "character": "为这个角色写一张动漫定妆图提示词：正面半身、纯色背景、五官发型服装与设定一致、表情自然、嘴部闭合无遮挡。",
    "scene": "为这个场景写一张动漫空镜背景图提示词：竖屏9:16、画面中无人物、写清空间结构、光照方向与主色调，画面中下部给人物留出站位空间。",
    "shot": "为这个镜头写一张动漫融合图提示词：把角色放进场景，画面里有且只有这一个角色；说话镜头用中近景、面部四分之三正面朝向镜头（不要纯侧脸）、人物约占画面高度60%、嘴唇闭合、嘴部无遮挡、头肩完整入画；背景里绝不出现第二个人（包括审判台后、被告席上的人）；动作幅度小、手臂不挡脸；光线透视跟场景底图一致。",
    "shot_empty": "为这个镜头写一张动漫分镜图提示词：这是无人物镜头，画面里不要出现任何角色，重点写环境、道具和氛围，光线色调与场景空镜图一致。",
}


def _shot_char_ids(obj: Any) -> list[str]:
    ids: list[str] = []
    for cid in (obj.characters or []) + [obj.speaker_id]:
        if cid and cid not in ids:
            ids.append(cid)
    return ids


def _default_meta(kind: str, obj: Any) -> str:
    if kind == "shot" and not _shot_char_ids(obj):
        return DEFAULT_META["shot_empty"]
    return DEFAULT_META[kind]

PROMPT_SYSTEM = f"""你是动漫短剧的图像提示词工程师。根据给定事实和用户的补充要求，输出两张提示词（严格 JSON）：
- en：直接喂给 FLUX 的英文提示词（单段英文，不加引号）。硬性要求：日式赛璐璐动漫风（{ANIME_STYLE}）；
  世界设定忠实于给定事实（{WORLD_NOTE}）；除角色定妆图/场景图外画面里只能有一个人物，无角色镜头则画面中不得出现任何人物；
  描述审判台、被告席等家具时不得附带坐在那里的人，背景、远景、景深里也不许出现任何第二个身影；
  角色身份、发型、服装与定妆图设定一致；光线、色调、透视与场景设定一致；
  说话镜头必须面部四分之三正面朝向镜头（face the camera in a three-quarter front view），严禁纯侧脸或背影；
  嘴唇闭合、嘴部无遮挡、头肩完整入画，动作幅度小、手臂不要挡脸（后续做口型动画，张嘴会和闭嘴基准帧打架）。
- zh：en 的忠实中文翻译，供人工审阅（保留 image 1 / image 2 这类指代不变）。
只输出 JSON：{{"zh": "...", "en": "..."}}，不要多余解释。"""


def _read(obj: Any, kind: str) -> dict[str, Any]:
    field = {"character": "portrait_prompt", "scene": "background_prompt", "shot": "image_prompt"}[kind]
    return dict(getattr(obj, field) or {})


def _write(obj: Any, kind: str, data: dict[str, Any]) -> None:
    field = {"character": "portrait_prompt", "scene": "background_prompt", "shot": "image_prompt"}[kind]
    setattr(obj, field, data)


def _facts(session: Session, kind: str, obj: Any) -> str:
    if kind == "character":
        return "\n".join(
            line for line in [
                f"角色名：{obj.name}（{obj.char_id}）",
                f"年龄：{obj.age}",
                f"外貌：{obj.appearance}",
                f"脸型五官：{obj.face}",
                f"发型：{obj.hairstyle}",
                f"服装：{obj.outfit}",
                f"体型：{obj.body}",
                f"特征：{obj.traits}",
            ] if line.split("：", 1)[1].strip()
        )
    if kind == "scene":
        return "\n".join(
            line for line in [
                f"场景名：{obj.name}（{obj.scene_id}）",
                f"空间结构：{obj.structure}",
                f"关键物件：{obj.objects}",
                f"光照：{obj.lighting}",
                f"色调：{obj.color}",
                f"人物活动区：{obj.activity_area}",
            ] if line.split("：", 1)[1].strip()
        )

    story = session.get(Story, obj.story_id)
    scene = next((s for s in story.scenes if s.scene_id == obj.scene_id), None) if story else None
    char_ids = _shot_char_ids(obj)
    names = []
    if story:
        for cid in char_ids:
            char = next((c for c in story.characters if c.char_id == cid), None)
            if char:
                names.append(f"{char.name}（{char.char_id}）")
    speaking = bool((obj.dialogue or "").strip())
    return "\n".join(
        line for line in [
            f"镜头类型：{obj.shot_type}（{'说话镜头，嘴唇必须闭合' if speaking else '无台词镜头'}）",
            f"角色：{'、'.join(names) or '无'}",
            f"场景：{(scene.name or scene.scene_id) if scene else (obj.scene_id or '未指定')}",
            f"台词：{obj.dialogue or '（无）'}",
            f"画面描述：{obj.visual_description}",
            f"背景描述：{obj.background_description}",
            f"构图：{obj.composition}",
            f"动作：{obj.action}",
            f"表情/情绪：{obj.expression}/{obj.emotion}",
        ] if line.split("：", 1)[1].strip()
    )


def _fallback(session: Session, kind: str, obj: Any) -> str:
    if kind == "character":
        return build_character_prompt(obj)
    if kind == "scene":
        return build_scene_prompt(obj)
    story = session.get(Story, obj.story_id)
    scene = next((s for s in story.scenes if s.scene_id == obj.scene_id), None) if story else None
    scene_name = (scene.name or scene.scene_id) if scene else ""
    char_ids = _shot_char_ids(obj)
    if not char_ids:
        desc = "；".join(p for p in [obj.visual_description, obj.composition, obj.action, obj.background_description] if p)
        return (
            f"Anime storyboard still, vertical 9:16, no people in frame. Scene: {scene_name}. "
            f"Shot: {desc}. {ANIME_STYLE}. {WORLD_NOTE}. No characters, empty environment plate."
        )
    names = [c.name or c.char_id for c in story.characters if c.char_id in char_ids] if story else []
    return build_composition_prompt(obj, scene_name, names)


def view_data(session: Session, kind: str, obj: Any) -> dict[str, Any]:
    """补上默认元提示词，前端拿到的永远是可编辑的完整三层。"""
    data = _read(obj, kind)
    if not (data.get("meta") or "").strip():
        data["meta"] = _default_meta(kind, obj)
    if not (data.get("en") or "").strip() and obj.current_asset_id:
        # 历史数据没存英文提示词时，用当前图的实际提示词回填，避免界面空白
        asset = session.get(Asset, obj.current_asset_id)
        if asset and (asset.prompt or "").strip():
            data["en"] = asset.prompt
    return data


def generate(session: Session, kind: str, obj: Any, meta: str | None = None) -> dict[str, Any]:
    """按元提示词让 LLM 重写 zh/en；LLM 失败退模板英文，不阻断。"""
    data = _read(obj, kind)
    if meta is not None and meta.strip():
        data["meta"] = meta.strip()
    meta_text = (data.get("meta") or "").strip() or _default_meta(kind, obj)
    user = f"用户补充要求：{meta_text}\n\n事实：\n{_facts(session, kind, obj)}"
    en = zh = ""
    try:
        out = LlmAdapter().chat_json(PROMPT_SYSTEM, user)
        en = str(out.get("en") or "").strip().strip('"').strip()
        zh = str(out.get("zh") or "").strip()
        if not en:
            raise ValueError("LLM 返回的英文提示词为空")
    except Exception as exc:  # noqa: BLE001  LLM 失败退模板，提示词层不硬拦
        log.warning("提示词 LLM 生成失败 kind=%s: %s", kind, exc)
        en = _fallback(session, kind, obj)
    data.update({"meta": meta_text, "en": en, "zh": zh})
    _write(obj, kind, data)
    session.flush()
    return data


TRANSLATE_SYSTEM = """你是动漫短剧的图像提示词翻译助手。把用户给出的中文提示词忠实翻译成一条可直接喂给 FLUX 参考图生图模型的英文提示词。
要求：单段英文、不加引号、不增删内容、不擅自美化；保留 image 1 / image 2 这类指代不变；只输出英文本身，不要任何解释。"""


def translate(
    session: Session, kind: str, obj: Any, *, meta: str | None, zh: str
) -> dict[str, Any]:
    """把用户改过的中文提示词翻译成英文，与 meta/zh 一起落库。

    与 generate 不同：翻译失败直接报错，不做模板兜底——保存用户意图优先于流程不中断。
    """
    text = (zh or "").strip()
    if not text:
        raise ModelError("中文提示词为空，无法翻译")
    data = _read(obj, kind)
    if meta is not None:
        data["meta"] = meta.strip()
    en = LlmAdapter().chat(TRANSLATE_SYSTEM, text).strip().strip('"').strip()
    if not en:
        raise ModelError("翻译结果为空，请重试")
    data.update({"zh": text, "en": en})
    _write(obj, kind, data)
    session.flush()
    return data


def ensure_en(session: Session, kind: str, obj: Any) -> str:
    """取英文提示词；没有就先按元提示词生成一次并落库。"""
    data = _read(obj, kind)
    en = str(data.get("en") or "").strip()
    if en:
        return en
    return generate(session, kind, obj)["en"]


REFS_SYSTEM_SUFFIX = """

本次是图生图：参考图按顺序给出（image 1 / image 2 / …）。
en 必须按「image 1 是…… / image 2 是……」的顺序写清每张参考图承担的作用（角色定妆图在前、场景空镜其次、其他分镜参考在后），
把角色放进场景并保持身份、发型、服装一致；参考图有几张就写到几张，不许遗漏。"""

TEXT2IMG_SYSTEM_SUFFIX = """

本次是文生图：这个镜头没有任何参考图。
en 按纯文字完整描述画面（角色外貌、服装、场景、光线、构图），不得出现「image 1 / image 2 / 参考图」之类的字样。"""


def _refs_suffix(refs: list[str] | None) -> str:
    return REFS_SYSTEM_SUFFIX if refs else TEXT2IMG_SYSTEM_SUFFIX


OPTIMIZE_SHOT_SYSTEM = f"""你是动漫短剧的图像提示词助手。用户会给出当前写的提示词（标注为「优化对象」或「已有中文草稿」）与镜头事实。请以用户写的这段为唯一内容依据，输出优化/重写后的提示词（严格 JSON）：

- 保留用户写的主题、动作、表情、景别、构图与氛围；不得改用镜头事实里的其他描述覆盖；用户没写到的人物、道具、动作不要凭空添加。
- 镜头事实只用于核对角色/场景称呼、台词意图，以及执行以下硬性约束；用户描述与它们冲突时按约束修正：
  日式赛璐璐动漫风（{ANIME_STYLE}）；{WORLD_NOTE}；
  画面里有且只有一个角色，背景、远景、景深里绝不出现第二个身影；无角色镜头不得出现任何人物；
  说话镜头面部四分之三正面朝镜头（face the camera in a three-quarter front view），严禁纯侧脸或背影；
  嘴唇闭合、嘴部无遮挡、头肩完整入画、手臂不挡脸（后续做口型动画）；竖屏 9:16。
- 另一语言版本只作对照；与用户的底稿冲突时，以底稿为准。
- en：单段英文，直接喂 FLUX，不加引号；zh：en 的忠实中文翻译（保留 image 1 / image 2 这类指代）。
只输出 JSON：{{"zh": "...", "en": "..."}}，不要多余解释。"""


def _shot_brief(session: Session, obj: Shot) -> str:
    """镜头最小事实：只给称呼与硬约束相关项，避免覆盖用户写的画面内容。"""
    story = session.get(Story, obj.story_id)
    scene = next((s for s in story.scenes if s.scene_id == obj.scene_id), None) if story else None
    names = []
    if story:
        for cid in _shot_char_ids(obj):
            char = next((c for c in story.characters if c.char_id == cid), None)
            if char:
                names.append(f"{char.name}（{char.char_id}）")
    speaking = bool((obj.dialogue or "").strip())
    return "\n".join([
        f"镜头类型：{obj.shot_type}（{'说话镜头，嘴唇必须闭合' if speaking else '无台词镜头'}）",
        f"角色：{'、'.join(names) or '无'}",
        f"场景：{(scene.name or scene.scene_id) if scene else (obj.scene_id or '未指定')}",
        f"台词：{obj.dialogue or '（无）'}",
    ])


def _ref_lines(refs: list[str] | None) -> list[str]:
    if not refs:
        return ["", "参考图：无（文生图；不得出现 image 1 / image 2 / 参考图之类的字样）"]
    return ["", "参考图顺序："] + [f"- image {i}: {label}" for i, label in enumerate(refs, start=1)]


def draft(
    session: Session,
    kind: str,
    obj: Any,
    *,
    zh: str | None = None,
    refs: list[str] | None = None,
) -> dict[str, Any]:
    """AI 草稿：返回中英两栏供前端填入输入框，不落库、不触发生图。

    分镜有中文底稿时以底稿为唯一依据重写；空白时才按镜头事实从零写。
    有参考图按图生图写（image 1/2…），没有参考图按文生图写。
    """
    if kind == "shot" and zh and zh.strip():
        lines = ["镜头事实（仅用于核对称呼与硬性约束，不要据此改写用户内容）：", _shot_brief(session, obj)]
        lines += _ref_lines(refs)
        lines += ["", f"已有中文草稿（以此为依据重写，不要改用事实里的其他动作/构图）：\n{zh.strip()}"]
        system = OPTIMIZE_SHOT_SYSTEM + _refs_suffix(refs)
    else:
        lines = ["事实：", _facts(session, kind, obj)]
        lines += _ref_lines(refs)
        system = PROMPT_SYSTEM + (_refs_suffix(refs) if kind == "shot" else "")
    en = zh_out = ""
    try:
        out = LlmAdapter().chat_json(system, "\n".join(lines))
        en = str(out.get("en") or "").strip().strip('"').strip()
        zh_out = str(out.get("zh") or "").strip()
        if not en:
            raise ValueError("LLM 返回的英文提示词为空")
    except Exception as exc:  # noqa: BLE001  草稿失败退模板，只填输入框
        log.warning("提示词草稿 LLM 失败 kind=%s: %s", kind, exc)
        en = _fallback(session, kind, obj)
    return {"zh": zh_out, "en": en}


OPTIMIZE_SYSTEM_SUFFIX = """

本次是「优化已有提示词」：用户会给出当前的中文/英文提示词，请在保留原意与既定事实（角色、场景、动作、台词意图）不变的前提下润色增强——
补全事实支持但缺失的景别、构图、光影、色调、人物状态等可执行细节；删除自相矛盾、冗余或违反上述硬性要求的描述；不要引入新的角色、道具或地点。
只输出 JSON：{"zh": "...", "en": "..."}，不要多余解释。"""


def optimize(
    session: Session,
    kind: str,
    obj: Any,
    *,
    meta: str | None = None,
    zh: str | None = None,
    en: str | None = None,
    refs: list[str] | None = None,
    basis: str = "zh",
) -> dict[str, Any]:
    """优化现有提示词，返回优化稿，不落库、不触发生图。

    分镜（kind=shot）以用户当前写的提示词为唯一依据：
    basis 指明哪一栏是用户最后编辑的（zh/en），另一栏只作对照；镜头事实只核对硬约束。
    有参考图按图生图写（image 1/2…），没有参考图按文生图写。
    角色/场景仍沿用「元提示词 + 事实」的优化方式。
    """
    data = _read(obj, kind)
    zh_in = (zh if zh is not None else str(data.get("zh") or "")).strip()
    en_in = (en if en is not None else str(data.get("en") or "")).strip()
    if not zh_in and not en_in:
        raise ModelError("中文和英文提示词都为空，先写点内容再优化")

    if kind == "shot":
        meta_text = ""
        primary_is_en = basis == "en" and bool(en_in)
        primary = en_in if primary_is_en else zh_in
        secondary = zh_in if primary_is_en else en_in
        lines = ["镜头事实（仅用于核对称呼与硬性约束，不要据此改写用户内容）：", _shot_brief(session, obj)]
        lines += _ref_lines(refs)
        lines += ["", f"当前{'英文' if primary_is_en else '中文'}提示词（优化对象，以此为准）：\n{primary}"]
        if secondary:
            lines += ["", f"另一语言版本（对照参考；如有冲突以优化对象为准）：\n{secondary}"]
        system = OPTIMIZE_SHOT_SYSTEM + _refs_suffix(refs)
    else:
        meta_text = (meta if meta is not None else (data.get("meta") or "")).strip() \
            or _default_meta(kind, obj)
        lines = [f"用户补充要求：{meta_text}", ""] if meta_text else []
        lines += ["事实：", _facts(session, kind, obj)]
        lines += _ref_lines(refs)
        if zh_in:
            lines += ["", f"当前中文提示词：\n{zh_in}"]
        if en_in:
            lines += ["", f"当前英文提示词：\n{en_in}"]
        system = PROMPT_SYSTEM + OPTIMIZE_SYSTEM_SUFFIX

    out = LlmAdapter().chat_json(system, "\n".join(lines))
    en_out = str(out.get("en") or "").strip().strip('"').strip()
    zh_out = str(out.get("zh") or "").strip() or zh_in
    if not en_out:
        raise ModelError("优化结果为空，请重试")
    return {"meta": meta_text, "zh": zh_out, "en": en_out}


def save(
    session: Session,
    kind: str,
    obj: Any,
    *,
    meta: str | None = None,
    zh: str | None = None,
    en: str | None = None,
) -> dict[str, Any]:
    data = _read(obj, kind)
    if meta is not None:
        data["meta"] = meta.strip()
    if zh is not None:
        data["zh"] = zh.strip()
    if en is not None:
        data["en"] = en.strip()
    _write(obj, kind, data)
    session.flush()
    return data


def with_revision(base: str, notes: list[str] | None) -> str:
    clean = [n.strip() for n in (notes or []) if n and n.strip()]
    return base + (("\nRevision: " + "; ".join(clean)) if clean else "")
