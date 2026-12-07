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
