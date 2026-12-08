"""生图 / 看图审核提示词（v5：日式赛璐璐动漫风）。

生图统一用英文骨架（本机 FLUX.2 klein 对英文更稳），中文业务描述只作为
Subject/Scene 片段拼进去；负面词反向排除照片写实，避免和口型驱动的动漫胸像打架。
"""
from __future__ import annotations

from typing import Any

ANIME_STYLE = (
    "japanese anime key visual, cel shading with clean line art and soft two-tone shadows, "
    "vivid filmic colors, sharp focus, high detail illustration"
)

# 反向排除：真人照片质感 + 常见结构崩坏 + 同框多人（本期要求一图一人）
NEGATIVE_PROMPT = (
    "photorealistic, live-action photo, realistic skin texture, 3d render, cgi, plastic doll, "
    "deformed, extra fingers, missing fingers, extra limbs, bad anatomy, mutated hands, "
    "duplicate person, two people, crowd, text, watermark, signature, blurry, low quality"
)

# 动漫只是画法，场景/服饰/道具仍要跟随剧本语境——不写这句 FLUX 会把「中式法庭」画成日本场景
WORLD_NOTE = (
    "anime is only the rendering style: architecture, interior, signage, uniforms and props "
    "must faithfully match the described cultural setting"
)

_CHARACTER_STYLE = (
    "character reference sheet, front-facing half-body, neutral pose, looking at camera, "
    "plain single-color background, no environment props"
)

_SCENE_STYLE = (
    "anime background art plate, empty scene with no people, wide establishing view, "
    "consistent light direction, leave open space in the middle-lower area for a character to stand"
)


def _clean(*parts: str) -> str:
    return "，".join(p.strip() for p in parts if p and p.strip())


def build_character_prompt(char: Any, repair_notes: list[str] | None = None) -> str:
    """角色标准图：正面半身，五官与嘴部清晰（后续胸像口型全靠这张定妆图的身份）。"""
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
        f"Anime character reference of {name}, {_CHARACTER_STYLE}, {ANIME_STYLE}. {WORLD_NOTE}. "
        f"Subject description: {desc}. "
        "Face clearly visible and unobstructed with lips gently closed, consistent identity for "
        "reuse in every shot."
    )
    if repair_notes:
        prompt += " Revision: " + "; ".join(repair_notes)
    return prompt


def build_scene_prompt(scene: Any, repair_notes: list[str] | None = None) -> str:
    """场景底图：无人空镜，锁死光照与色调，供同场景多镜头复用。"""
    desc = _clean(
        getattr(scene, "structure", ""),
        getattr(scene, "objects", ""),
        getattr(scene, "lighting", ""),
        getattr(scene, "color", ""),
        getattr(scene, "activity_area", ""),
        getattr(scene, "name", ""),
    )
    prompt = (
        f"Anime scene background, vertical 9:16 framing, {_SCENE_STYLE}, {ANIME_STYLE}. {WORLD_NOTE}. "
        f"Scene description: {desc}. No people, no characters in frame."
    )
    if repair_notes:
        prompt += " Revision: " + "; ".join(repair_notes)
    return prompt


def build_composition_prompt(
    shot: Any, scene_name: str, char_names: list[str], repair_notes: list[str] | None = None
) -> str:
    """人物 + 场景融合图：一图一人，说话镜头预留给胸像裁剪的口型区。"""
    desc = _clean(
        getattr(shot, "visual_description", ""),
        getattr(shot, "background_description", ""),
        getattr(shot, "composition", ""),
        getattr(shot, "action", ""),
        getattr(shot, "expression", ""),
        getattr(shot, "emotion", ""),
    )
    chars = "、".join(char_names) if char_names else "the character"
    speaking = bool((getattr(shot, "dialogue", "") or "").strip())
    framing = (
        "medium close-up, the single character occupies about 60% of the frame height, "
        "face toward camera or three-quarter view, head and shoulders well inside frame so a bust "
        "area can be cropped for lip-sync. LIPS CLOSED AND RELAXED, mouth not open, teeth not "
        "showing — this is a silent still whose mouth is animated later, so an open mouth here "
        "breaks the lip-sync base frame"
        if speaking
        else "medium shot, single character fully readable, face visible, room around the figure"
    )
    prompt = (
        f"Anime composite still, vertical 9:16. Place {chars} into the scene: {scene_name}. "
        f"Framing: {framing}. Action and mood: {desc}. "
        "Exactly one character visible in the entire frame — no second person anywhere, "
        "background empty of bystanders (no one behind the judge's bench or seated at the dock); "
        "furniture alone must not include people. "
        "Keep the character's face, hairstyle and outfit identical to the reference portrait; "
        f"match the scene's light direction, color temperature and perspective; {ANIME_STYLE}. {WORLD_NOTE}."
    )
    if repair_notes:
        prompt += " Revision: " + "; ".join(repair_notes)
    return prompt


# ---------- 审核（默认关闭，REVIEW_ENABLED=1 时按动漫标准检查）----------

REVIEW_SYSTEM = """你是动漫美术质检审核员。按给定资产类型检查图片，只输出指定 JSON，不要多余解释。
检查项：是否为统一日式赛璐璐动漫风（出现真人照片质感/3D 渲染即判不通过）；五官、手部、肢体有无崩坏；
是否与文字描述一致；构图是否竖屏、是否只有一个角色、说话镜头的嘴部是否**闭合且无遮挡**（张嘴说话算不通过，口型由后续口型模型驱动）；光照透视是否与场景匹配。
输出 JSON：
{
  "passed": true/false,
  "score": 0-100 的整数,
  "issues": [{"type": "问题类型", "description": "具体问题"}],
  "repair_suggestion": ["可执行的修正建议"]
}
问题类型枚举：STYLE_DEVIATION / CHARACTER_INCONSISTENCY / ANATOMY_ERROR / MULTI_CHARACTER /
COMPOSITION_ERROR / LIGHTING_MISMATCH / PERSPECTIVE_ERROR / MOUTH_OCCLUDED /
BLUR_LOW_QUALITY / OTHER。
"""

REVIEW_USER_TEMPLATE = """资产类型：{asset_type}
画面应满足的描述：
{context}

请审核这张图。"""

ASSET_TYPE_LABEL = {
    "CHARACTER": "角色标准图：动漫画风、五官发型服装一致、正脸无遮挡、纯色背景",
    "SCENE": "场景底图：动漫空镜、画面中无人物、光照色调可作为同场景镜头基准",
    "COMPOSITION": "人物融合图：只有一个角色、身份服装与定妆图一致、竖屏构图、光照透视匹配场景",
    "BUST": "胸像裁剪：头肩完整、嘴部清晰、无截断、与融合图同源",
}
