"""生图 / 看图审核提示词。

本期固定真人写实；生图 Prompt 以英文骨架 + 角色/场景描述拼装（§9.5），
统一带动漫 / 卡通 / 3D/Q 版负面约束。审核用中文向 VL 描述检查项。
"""
from __future__ import annotations

from typing import Any

NEGATIVE_PROMPT = (
    "anime, cartoon, 3d render, chibi, illustration, doll, drawing, painting, "
    "deformed, extra fingers, missing fingers, extra limbs, bad anatomy, "
    "blurry, low quality, watermark, text"
)

_REALISTIC_STYLE = (
    "realistic live-action photograph, cinematic lighting, photorealistic skin texture, "
    "high detail, plain simple background, no scene environment"
)

_SCENE_STYLE = (
    "realistic live-action cinematic background plate, empty scene with no people, "
    "natural lighting, leave open space for characters to stand, photorealistic, high detail"
)


def _clean(*parts: str) -> str:
    return "，".join(p.strip() for p in parts if p and p.strip())


def build_character_prompt(char: Any, repair_notes: list[str] | None = None) -> str:
    """角色标准图 Prompt：正面半身参考立绘，纯色/简单背景。"""
    desc = _clean(
        getattr(char, "age", ""),
        getattr(char, "appearance", ""),
        getattr(char, "face", ""),
        getattr(char, "hairstyle", ""),
        getattr(char, "outfit", ""),
        getattr(char, "body", ""),
        getattr(char, "traits", ""),
    )
    name = getattr(char, "name", "") or "character"
    prompt = (
        f"Portrait reference sheet of {name}, front-facing half-body, {_REALISTIC_STYLE}. "
        f"Subject description: {desc}. "
        "Neutral pose, looking at camera, consistent identity."
    )
    if repair_notes:
        prompt += " Revision: " + "; ".join(repair_notes)
    return prompt


def build_scene_prompt(scene: Any, repair_notes: list[str] | None = None) -> str:
    """场景背景图 Prompt：无人空镜，预留人物活动区。"""
    desc = _clean(
        getattr(scene, "structure", ""),
        getattr(scene, "objects", ""),
        getattr(scene, "lighting", ""),
        getattr(scene, "color", ""),
        getattr(scene, "activity_area", ""),
        getattr(scene, "name", ""),
    )
    prompt = (
        f"Empty background scene, {_SCENE_STYLE}. Scene description: {desc}. "
        "No people, no characters in frame."
    )
    if repair_notes:
        prompt += " Revision: " + "; ".join(repair_notes)
    return prompt


def build_composition_prompt(shot: Any, scene_name: str, char_names: list[str], repair_notes: list[str] | None = None) -> str:
    """人物 + 场景融合图 Prompt：多参考图合成，保持角色身份与场景光照一致。"""
    desc = _clean(
        getattr(shot, "visual_description", ""),
        getattr(shot, "background_description", ""),
        getattr(shot, "composition", ""),
        getattr(shot, "action", ""),
        getattr(shot, "expression", ""),
        getattr(shot, "emotion", ""),
    )
    chars = "、".join(char_names) if char_names else "the character"
    prompt = (
        f"Cinematic realistic composite shot. Place {chars} into the scene: {scene_name}. "
        f"Composition and action: {desc}. "
        "Keep each character's identity, face, hairstyle and outfit consistent with the reference portraits; "
        "match the scene lighting, perspective, shadows and occlusion; natural body proportions, realistic live-action photo."
    )
    if repair_notes:
        prompt += " Revision: " + "; ".join(repair_notes)
    return prompt


# ---------- 审核 ----------

REVIEW_SYSTEM = """你是图像质检审核员。按给定资产类型检查图片，只输出指定 JSON，不要多余解释。
检查项：真人写实照片质感；五官/肢体正常无畸形；与描述是否一致；构图/光照/比例是否合理；有无动漫、卡通、3D、Q 版、插画风格。
输出 JSON：
{
  "passed": true/false,
  "score": 0-100 的整数,
  "issues": [{"type": "问题类型", "description": "具体问题"}],
  "repair_suggestion": ["可执行的修正建议"]
}
问题类型枚举：CHARACTER_INCONSISTENCY / COMPOSITION_ERROR / LIGHTING_MISMATCH /
PERSPECTIVE_ERROR / PROPORTION_ERROR / SHADOW_ERROR / BACKGROUND_RESIDUE /
BLUR_LOW_QUALITY / STYLE_DEVIATION / OTHER。
"""

REVIEW_USER_TEMPLATE = """资产类型：{asset_type}
画面应满足的描述：
{context}

请审核这张图。"""

ASSET_TYPE_LABEL = {
    "CHARACTER": "角色标准图：外貌、五官、发型、服装、身份一致性、画风统一",
    "SCENE": "场景背景图：空间结构、环境物件、光照、构图、留白活动区、画面中无人物",
    "COMPOSITION": "人物融合图：人物身份/服装、位置、比例、光照匹配、透视、阴影、遮挡",
}
