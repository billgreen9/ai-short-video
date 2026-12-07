"""合并分镜组：组内镜头共用一张画布图片，口型/配音仍按镜头逐个。

group_tag 为空表示未合并——每个镜头各自出图（旧故事默认走这条）。
合并是纯人工操作（UI 勾选合并），拆分镜不会自动生成分组。
"""
from __future__ import annotations

from ..db.models import Shot, Story


def group_tag(shot: Shot) -> str:
    return (shot.group_tag or "").strip()


def group_members(story: Story, shot: Shot) -> list[Shot]:
    """同组镜头按 sequence 排序；未合并返回自己。"""
    tag = group_tag(shot)
    if not tag:
        return [shot]
    members = [s for s in story.shots if group_tag(s) == tag]
    members.sort(key=lambda s: s.sequence)
    return members or [shot]


def image_groups(story: Story) -> list[list[Shot]]:
    """按出图单位分组：同一分镜组一组；未合并镜头每镜一组。顺序按最早 sequence。"""
    by_key: dict[str, list[Shot]] = {}
    order: list[str] = []
    for shot in sorted(story.shots, key=lambda x: x.sequence):
        key = group_tag(shot) or f"__shot{shot.id}"
        if key not in by_key:
            by_key[key] = []
            order.append(key)
        by_key[key].append(shot)
    return [by_key[k] for k in order]


def image_node_key(members: list[Shot]) -> str:
    """画布图片节点的稳定标识：合并组用组名，独立镜头用镜头主键。"""
    tag = group_tag(members[0])
    return f"grp:{tag}" if tag else f"shot:{members[0].id}"
