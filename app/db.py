"""数据库连接池与查询封装"""
import logging
import os
from contextlib import contextmanager

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from . import config

log = logging.getLogger(__name__)

_pool: ConnectionPool | None = None


def init_pool() -> ConnectionPool:
    """懒加载连接池，进程内复用，避免每次查询新建连接。"""
    global _pool
    if _pool is None:
        _pool = ConnectionPool(
            conninfo=config.PG_DSN,
            min_size=config.PG_POOL_MIN,
            max_size=config.PG_POOL_MAX,
            kwargs={"row_factory": dict_row},
            open=False,
        )
        _pool.open(wait=True, timeout=10)
        log.info("PostgreSQL 连接池已启动 (min=%s, max=%s)", config.PG_POOL_MIN, config.PG_POOL_MAX)
    return _pool


@contextmanager
def connection():
    pool = init_pool()
    with pool.connection() as conn:
        yield conn


def init_schema() -> None:
    path = os.path.join(config.SQL_DIR, "schema.sql")
    with open(path, "r", encoding="utf-8") as fh:
        ddl = fh.read()
    with connection() as conn:
        conn.execute(ddl)
    log.info("数据库结构已就绪")


def fetch_all(sql: str, params: tuple | dict = ()) -> list[dict]:
    with connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()


def fetch_one(sql: str, params: tuple | dict = ()) -> dict | None:
    with connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone()


def execute(sql: str, params: tuple | dict = ()) -> int:
    with connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.rowcount
