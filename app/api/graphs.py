"""画布 CRUD 与整图保存"""
from fastapi import APIRouter, Query
from psycopg.types.json import Jsonb

from .. import db
from ..errors import ApiError
from ..services.graph import validate_graph
from ..services.providers import ProviderError, text_ark
from ..services.providers.text_ark import has_chinese
from .schemas import CreateGraphRequest, PatchGraphRequest, SaveGraphRequest

router = APIRouter(prefix="/api", tags=["graphs"])

DEFAULT_GRAPH = {
    "version": 1,
    "viewport": {"x": 0, "y": 0, "zoom": 1},
    "nodes": [],
    "edges": [],
}

# 生成类节点：提示词需要中英双语（prompt=生成用英文，promptZh=编辑用中文）
_MEDIA_NODE_TYPES = {"image_gen", "video_gen"}


def _sync_bilingual_prompts(stored_graph: dict, graph: dict) -> dict[str, dict]:
    """保存时维护节点双语提示词。

    - promptZh 变了（与 promptZhSynced 不一致）→ 翻译为英文写回 prompt；
    - 只有一段中文 prompt → 移入 promptZh 并翻译出英文；
    - 英文提示词首次入库或刚改过 → 补一份中文译文（失败留给下次变更）。
    返回服务端改写过的节点字段，供编辑器同步本地状态。
    """
    stored = {
        item.get("id"): item.get("data") or {}
        for item in stored_graph.get("nodes") or []
        if isinstance(item, dict)
    }
    updates: dict[str, dict] = {}
    for item in graph.get("nodes") or []:
        if not isinstance(item, dict) or item.get("type") not in _MEDIA_NODE_TYPES:
            continue
        data = item.get("data")
        if not isinstance(data, dict):
            continue
        en = str(data.get("prompt") or "").strip()
        zh = str(data.get("promptZh") or "").strip()
        synced = str(data.get("promptZhSynced") or "").strip()
        old = stored.get(item.get("id")) or {}
        old_en = str(old.get("prompt") or "").strip()
        patch: dict[str, str] = {}
        if zh and has_chinese(zh):
            if zh != synced or not en:
                patch["prompt"] = text_ark.translate_with_fallback(zh)
                patch["promptZhSynced"] = zh
        elif en and has_chinese(en):
            patch["promptZh"] = en
            patch["prompt"] = text_ark.translate_with_fallback(en)
            patch["promptZhSynced"] = en
        elif en and (item.get("id") not in stored or en != old_en):
            try:
                zh_text = text_ark.translate_to_chinese(en)
            except ProviderError:
                zh_text = ""
            if zh_text and has_chinese(zh_text):
                patch["promptZh"] = zh_text
                patch["promptZhSynced"] = zh_text
        if patch:
            data.update(patch)
            updates[str(item.get("id") or "")] = patch
    return updates


def _get_graph_row(graph_id: int) -> dict:
    row = db.fetch_one(
        "SELECT * FROM sv_graph WHERE id = %s AND deleted_at IS NULL", (graph_id,)
    )
    if row is None:
        raise ApiError("GRAPH_NOT_FOUND", "画布不存在", 404)
    return row


@router.get("/graphs")
def list_graphs(
    limit: int = Query(default=20, ge=1, le=50),
    before_id: int | None = Query(default=None),
) -> dict:
    if before_id is None:
        rows = db.fetch_all(
            """
            SELECT id, title, cover_url, revision, created_at, updated_at
            FROM sv_graph
            WHERE deleted_at IS NULL
            ORDER BY id DESC
            LIMIT %s
            """,
            (limit + 1,),
        )
    else:
        rows = db.fetch_all(
            """
            SELECT id, title, cover_url, revision, created_at, updated_at
            FROM sv_graph
            WHERE deleted_at IS NULL AND id < %s
            ORDER BY id DESC
            LIMIT %s
            """,
            (before_id, limit + 1),
        )

    has_next = len(rows) > limit
    items = rows[:limit]
    return {
        "items": items,
        "has_next": has_next,
        "next_before_id": items[-1]["id"] if items and has_next else None,
    }


@router.post("/graphs", status_code=201)
def create_graph(payload: CreateGraphRequest) -> dict:
    row = db.fetch_one(
        """
        INSERT INTO sv_graph (title, graph_json)
        VALUES (%s, %s)
        RETURNING id, title, revision, graph_json, cover_url, created_at, updated_at
        """,
        (payload.title.strip() or "未命名画布", Jsonb(DEFAULT_GRAPH)),
    )
    return row


@router.get("/graphs/{graph_id}")
def get_graph(graph_id: int) -> dict:
    row = _get_graph_row(graph_id)
    return {
        "id": row["id"],
        "title": row["title"],
        "revision": row["revision"],
        "cover_url": row["cover_url"],
        "graph": row["graph_json"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


@router.patch("/graphs/{graph_id}")
def patch_graph(graph_id: int, payload: PatchGraphRequest) -> dict:
    _get_graph_row(graph_id)
    if payload.title is not None:
        title = payload.title.strip() or "未命名画布"
        updated = db.fetch_one(
            """
            UPDATE sv_graph SET title = %s, updated_at = now()
            WHERE id = %s RETURNING id, title, revision, updated_at
            """,
            (title, graph_id),
        )
        return updated
    return {"id": graph_id}


@router.delete("/graphs/{graph_id}")
def delete_graph(graph_id: int) -> dict:
    _get_graph_row(graph_id)
    db.execute(
        "UPDATE sv_graph SET deleted_at = now(), updated_at = now() WHERE id = %s",
        (graph_id,),
    )
    return {"ok": True}


@router.put("/graphs/{graph_id}/graph")
def save_graph(graph_id: int, payload: SaveGraphRequest) -> dict:
    graph = payload.graph.model_dump()
    validate_graph(graph)

    current = db.fetch_one(
        "SELECT revision, graph_json FROM sv_graph WHERE id = %s AND deleted_at IS NULL",
        (graph_id,),
    )
    if current is None:
        raise ApiError("GRAPH_NOT_FOUND", "画布不存在", 404)
    if current["revision"] != payload.revision:
        raise ApiError(
            "REVISION_CONFLICT",
            f"画布已在其他地方被修改（当前版本 {current['revision']}）",
            409,
        )

    # 翻译在锁外完成（LLM 有网络耗时），随后事务内再次校验 revision
    prompts = _sync_bilingual_prompts(current["graph_json"] or {}, graph)

    with db.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT revision FROM sv_graph WHERE id = %s AND deleted_at IS NULL FOR UPDATE",
                (graph_id,),
            )
            row = cur.fetchone()
            if row is None:
                raise ApiError("GRAPH_NOT_FOUND", "画布不存在", 404)
            if row["revision"] != payload.revision:
                raise ApiError(
                    "REVISION_CONFLICT",
                    f"画布已在其他地方被修改（当前版本 {row['revision']}）",
                    409,
                )

            cur.execute(
                """
                UPDATE sv_graph
                SET graph_json = %s, revision = revision + 1, updated_at = now()
                WHERE id = %s
                RETURNING revision, updated_at
                """,
                (Jsonb(graph), graph_id),
            )
            updated = cur.fetchone()

    return {
        "revision": updated["revision"],
        "updated_at": updated["updated_at"],
        "prompts": prompts,
    }
