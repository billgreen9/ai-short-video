"""Redis 并发信号量：按节点并发分组限流"""
import logging

import redis

from .. import config

log = logging.getLogger(__name__)

_client: redis.Redis | None = None


def client() -> redis.Redis:
    global _client
    if _client is None:
        _client = redis.Redis.from_url(config.REDIS_URL, decode_responses=True)
    return _client


def _limit(group: str) -> int:
    return max(1, int(config.NODE_CONCURRENCY.get(group, 2)))


def try_acquire(group: str) -> bool:
    """非阻塞抢槽位，抢不到直接返回 False，由 worker 下一轮重试。"""
    key = f"{config.SEM_KEY_PREFIX}{group}"
    try:
        current = client().incr(key)
        client().expire(key, config.SEM_TTL_SECONDS)
        if current > _limit(group):
            client().decr(key)
            return False
        return True
    except redis.RedisError as exc:
        # Redis 异常时不阻塞执行，退化为不限流
        log.warning("Redis 不可用，跳过并发限流: %s", exc)
        return True


def release(group: str) -> None:
    key = f"{config.SEM_KEY_PREFIX}{group}"
    try:
        if client().decr(key) < 0:
            client().set(key, 0)
    except redis.RedisError as exc:
        log.warning("Redis 不可用，释放槽位失败: %s", exc)


def reset_all() -> None:
    """worker 启动时清空槽位计数：上一进程被强杀留下的占位会阻塞排队直到 TTL。"""
    try:
        keys = list(client().scan_iter(f"{config.SEM_KEY_PREFIX}*"))
        if keys:
            client().delete(*keys)
            log.info("已重置遗留信号量: %s", keys)
    except redis.RedisError as exc:
        log.warning("Redis 不可用，重置信号量失败: %s", exc)
