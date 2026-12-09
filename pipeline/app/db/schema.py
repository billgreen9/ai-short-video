"""v5 结构增量：`create_all` 只建新表，不给已有表加列，这里做幂等 ALTER。

本地库无 alembic，历史 `pl_*` 表已在跑，故新列一律带默认值、旧行无需回填。
每条语句独立事务：Postgres 里单条失败会中止整个事务，逐条提交才能跳过已存在的对象。
"""
from __future__ import annotations

import logging

from sqlalchemy import text

from .base import Base, engine

log = logging.getLogger(__name__)

STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE pl_story ADD COLUMN IF NOT EXISTS stage VARCHAR(32) NOT NULL DEFAULT 'DRAFT'",
    "ALTER TABLE pl_story ADD COLUMN IF NOT EXISTS video_target VARCHAR(16) NOT NULL DEFAULT '360x640'",
    "CREATE INDEX IF NOT EXISTS ix_pl_story_stage ON pl_story (stage)",
    "ALTER TABLE pl_shot ADD COLUMN IF NOT EXISTS bust_box JSONB NOT NULL DEFAULT '{}'::jsonb",
    "ALTER TABLE pl_shot ADD COLUMN IF NOT EXISTS head_box JSONB NOT NULL DEFAULT '{}'::jsonb",
    "ALTER TABLE pl_shot ADD COLUMN IF NOT EXISTS mouth_box JSONB NOT NULL DEFAULT '{}'::jsonb",
    "ALTER TABLE pl_shot ADD COLUMN IF NOT EXISTS talk_task_id BIGINT",
    # v5.3：分镜恢复结构化存储，markdown 草稿与机位列撤销（均已确认无数据）
    "ALTER TABLE pl_script DROP COLUMN IF EXISTS shots_md",
    "ALTER TABLE pl_script DROP COLUMN IF EXISTS shots_md_synced",
    "ALTER TABLE pl_script DROP COLUMN IF EXISTS chat",
    "ALTER TABLE pl_shot DROP COLUMN IF EXISTS setup",
    "ALTER TABLE pl_shot ADD COLUMN IF NOT EXISTS group_tag VARCHAR(32) NOT NULL DEFAULT ''",
    # v5.4：画布改造（融合图/胸像下线，裁剪下沉数字人）
    "ALTER TABLE pl_talk_task ADD COLUMN IF NOT EXISTS image_asset_id BIGINT",
    "ALTER TABLE pl_talk_task ADD COLUMN IF NOT EXISTS image_path TEXT",
    "ALTER TABLE pl_talk_task ADD COLUMN IF NOT EXISTS image_url TEXT",
    "ALTER TABLE pl_talk_task ADD COLUMN IF NOT EXISTS spec VARCHAR(16) NOT NULL DEFAULT ''",
    "ALTER TABLE pl_talk_task ADD COLUMN IF NOT EXISTS crop_box JSONB NOT NULL DEFAULT '{}'::jsonb",
    # 旧胸像列不再写入，但有 NOT NULL 无默认值，补默认值让新 INSERT 不报错
    "ALTER TABLE pl_talk_task ALTER COLUMN bust_size SET DEFAULT ''",
    "ALTER TABLE pl_talk_task ALTER COLUMN head_box SET DEFAULT '{}'::jsonb",
    "ALTER TABLE pl_talk_task ALTER COLUMN mouth_box SET DEFAULT '{}'::jsonb",
    # v5.5：提示词双语（prompt=英文生成用，prompt_zh=中文编辑源）
    "ALTER TABLE pl_canvas_node ADD COLUMN IF NOT EXISTS prompt_zh TEXT",
    # v5.6：去掉原画布，阶段拆为 角色图→场景图→融合图与口型；旧阶段就地映射
    "UPDATE pl_story SET stage = 'BOARDS' WHERE stage IN ('CANVAS', 'COMPOSITION', 'TALKING')",
    "UPDATE pl_story SET stage = 'ROLES' WHERE stage = 'ASSETS'",
    # 镜头融合图提示词三层：{meta, zh, en}
    "ALTER TABLE pl_shot ADD COLUMN IF NOT EXISTS image_prompt JSONB NOT NULL DEFAULT '{}'::jsonb",
    # v5.7 分镜生成改版：放弃制作 / 参考图显式列表 / 提示词模式；MATERIALS 阶段并入 BOARDS
    "ALTER TABLE pl_shot ADD COLUMN IF NOT EXISTS abandoned BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE pl_shot ADD COLUMN IF NOT EXISTS reference_refs JSONB NOT NULL DEFAULT '{}'::jsonb",
    "ALTER TABLE pl_shot ADD COLUMN IF NOT EXISTS prompt_mode VARCHAR(16) NOT NULL DEFAULT 'single'",
    # v5.8：分镜生成尺寸可按镜头自定义（空串=全局 comp_size）
    "ALTER TABLE pl_shot ADD COLUMN IF NOT EXISTS gen_size VARCHAR(16) NOT NULL DEFAULT ''",
    # v5.9：分镜视频历史与人工采用（空=取最新 CLIP 版本）
    "ALTER TABLE pl_shot ADD COLUMN IF NOT EXISTS clip_asset_id BIGINT",
    "UPDATE pl_story SET stage = 'BOARDS' WHERE stage = 'MATERIALS'",
)


def ensure_schema() -> dict[str, list[str]]:
    """建表 + 补列，返回实际生效与失败的语句（失败只告警，不阻塞服务启动）。"""
    Base.metadata.create_all(engine)
    ok: list[str] = []
    failed: list[str] = []
    for stmt in STATEMENTS:
        try:
            with engine.begin() as conn:
                conn.execute(text(stmt))
            ok.append(stmt)
        except Exception as exc:  # noqa: BLE001  表不存在/权限不足时继续跑其余语句
            failed.append(stmt)
            log.warning("结构增量失败: %s (%s)", stmt, exc)
    if ok:
        log.info("v5 结构增量生效 %d 条", len(ok))
    return {"applied": ok, "failed": failed}
