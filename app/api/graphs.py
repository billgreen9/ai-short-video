"""画布 CRUD 与整图保存"""
from fastapi import APIRouter, Query
from psycopg.types.json import Jsonb

from .. import db
from ..errors import ApiError
from ..services.graph import validate_graph
from .schemas import CreateGraphRequest, PatchGraphRequest, SaveGraphRequest

router = APIRouter(prefix="/api", tags=["graphs"])

DEFAULT_GRAPH = {
    "version": 1,
    "viewport": {"x": 0, "y": 0, "zoom": 1},
    "nodes": [],
    "edges": [],
}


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

    return {"revision": updated["revision"], "updated_at": updated["updated_at"]}
