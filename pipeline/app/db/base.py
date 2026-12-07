"""SQLAlchemy 引擎与会话（独立 metadata，前缀 pl_）。"""
from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from ..config import settings


class Base(DeclarativeBase):
    pass


engine = create_engine(
    settings.pg_dsn,
    pool_size=settings.pg_pool_min,
    max_overflow=settings.pg_pool_max - settings.pg_pool_min,
    pool_pre_ping=True,
    future=True,
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


def get_session():
    """FastAPI 依赖：提供请求级会话。"""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def init_db() -> None:
    """建表（仅 pl_*）+ v5 补列；不触碰旧 sv_*/cut_* 表。"""
    from . import models  # noqa: F401  注册模型
    from .schema import ensure_schema

    ensure_schema()
