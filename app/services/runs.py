"""节点执行的建单、依赖解析与状态流转"""
import hashlib
from datetime import datetime, timedelta, timezone

from psycopg.types.json import Jsonb

from .. import db, config
from ..errors import ApiError
from . import storage
from .graph import build_fingerprint, effective_prompt, topo_order, validate_graph
from .node_specs import GENERATIVE_TYPES

VALUE_NODE_TYPES = {"text", "image_asset", "video_asset"}


# ---------------------------------------------------------------- 查询
def latest_runs_by_node(graph_id: int) -> dict[str, dict]:
    rows = db.fetch_all(
        """
        SELECT DISTINCT ON (node_id) *
        FROM sv_node_run
        WHERE graph_id = %s
        ORDER BY node_id, id DESC
        """,
        (graph_id,),
    )
    return {row["node_id"]: row for row in rows}


def latest_succeeded(graph_id: int, node_id: str) -> dict | None:
    return db.fetch_one(
        """
        SELECT * FROM sv_node_run
        WHERE graph_id = %s AND node_id = %s AND status = 'succeeded'
        ORDER BY id DESC LIMIT 1
        """,
        (graph_id, node_id),
    )


def succeeded_counts(graph_id: int) -> dict[str, int]:
    rows = db.fetch_all(
        """
        SELECT node_id, COUNT(*) AS cnt
        FROM sv_node_run
        WHERE graph_id = %s AND status = 'succeeded'
        GROUP BY node_id
        """,
        (graph_id,),
    )
    return {row["node_id"]: int(row["cnt"]) for row in rows}


def succeeded_runs(graph_id: int, node_id: str, limit: int = 40) -> list[dict]:
    return db.fetch_all(
        """
        SELECT * FROM sv_node_run
        WHERE graph_id = %s AND node_id = %s AND status = 'succeeded'
        ORDER BY id DESC
        LIMIT %s
        """,
        (graph_id, node_id, limit),
    )


def delete_succeeded_run(
    graph_id: int, node_id: str, run_id: int, delete_files: bool = False
) -> dict:
    """删除历史版本（仅成功产物），可选同步删除云盘文件。"""
    row = db.fetch_one(
        "SELECT id, status, output FROM sv_node_run WHERE id = %s AND graph_id = %s AND node_id = %s",
        (run_id, graph_id, node_id),
    )
    if row is None or row["status"] != "succeeded":
        raise ApiError("RUN_NOT_FOUND", "版本不存在或不可删除", 404)
    file_deleted = None
    if delete_files:
        output = row.get("output") or {}
        url = output.get("url") if isinstance(output, dict) else None
        file_deleted = storage.delete_file_by_url(url) if url else False
    db.execute("DELETE FROM sv_node_run WHERE id = %s", (run_id,))
    count = db.fetch_one(
        """
        SELECT COUNT(*) AS cnt FROM sv_node_run
        WHERE graph_id = %s AND node_id = %s AND status = 'succeeded'
        """,
        (graph_id, node_id),
    )
    return {"remaining": int(count["cnt"]) if count else 0, "file_deleted": file_deleted}


def purge_node_files(
    graph_id: int, graph: dict, node_id: str, extra_urls: list[str] | None = None
) -> dict:
    """删除节点关联的云盘文件：素材地址 + 所有成功版本的产物。"""
    urls: set[str] = set()
    node = next((item for item in graph.get("nodes", []) if item.get("id") == node_id), None)
    asset_url = ((node or {}).get("data") or {}).get("assetUrl")
    if isinstance(asset_url, str) and asset_url:
        urls.add(asset_url)
    for url in extra_urls or []:
        if isinstance(url, str) and url:
            urls.add(url)
    rows = db.fetch_all(
        """
        SELECT output FROM sv_node_run
        WHERE graph_id = %s AND node_id = %s AND status = 'succeeded'
        """,
        (graph_id, node_id),
    )
    for row in rows:
        output = row.get("output") or {}
        url = output.get("url") if isinstance(output, dict) else None
        if isinstance(url, str) and url:
            urls.add(url)
    deleted = sum(1 for url in urls if storage.delete_file_by_url(url))
    return {"requested": len(urls), "deleted": deleted}


def get_run(run_id: int) -> dict | None:
    return db.fetch_one("SELECT * FROM sv_node_run WHERE id = %s", (run_id,))


def active_run_for_node(node_id: str) -> dict | None:
    """同一节点同一时刻只允许一个任务排队/执行。"""
    return db.fetch_one(
        """
        SELECT * FROM sv_node_run
        WHERE node_id = %s AND status IN ('pending', 'running')
        ORDER BY id DESC LIMIT 1
        """,
        (node_id,),
    )


def changed_runs_since(graph_id: int, since: datetime) -> list[dict]:
    return db.fetch_all(
        """
        SELECT * FROM sv_node_run
        WHERE graph_id = %s AND updated_at > %s
        ORDER BY updated_at, id
        """,
        (graph_id, since),
    )


# ---------------------------------------------------------------- 依赖解析
def _selected_run_id(graph_id: int, source: dict) -> int | None:
    """上游节点手动指定的默认版本：必须是该节点成功完成的历史 run。"""
    selected = (source.get("data") or {}).get("selectedRunId")
    if not isinstance(selected, int) or isinstance(selected, bool):
        return None
    row = get_run(selected)
    if (
        row is None
        or row["graph_id"] != graph_id
        or row["node_id"] != source["id"]
        or row["status"] != "succeeded"
    ):
        return None
    return int(selected)


def _resolve_upstream(
    graph_id: int, graph: dict, node: dict, scheduled: dict[str, int]
) -> tuple[dict, dict, dict, bool]:
    """返回 (depends_on, 已就绪输入值, 指纹用上游标识, 是否就绪)。

    同一端口允许多条连线（如时间线的视频片段）：聚合为 multi 结构，保持连线顺序。
    """
    node_by_id = {n["id"]: n for n in graph.get("nodes") or []}
    per_port: dict[str, list[dict]] = {}

    for edge in graph.get("edges") or []:
        if edge.get("target") != node["id"]:
            continue
        source = node_by_id.get(edge.get("source"))
        if source is None:
            continue
        source_type = source["type"]
        data = source.get("data") or {}

        # 节点只有一个输入端子，逻辑端口按上游类型归类
        if source_type == "text":
            port = "text"
            value = data.get("prompt") or ""
            entry = {
                "depends": {"type": "value", "value": value},
                "input": value,
                "fingerprint": "text:" + hashlib.sha1(value.encode("utf-8")).hexdigest()[:16],
            }

        elif source_type in ("image_asset", "video_asset", "audio_asset"):
            port = source_type.rsplit("_", 1)[0]
            value = data.get("assetUrl") or ""
            if not value:
                return {}, {}, {}, False
            entry = {
                "depends": {"type": "value", "value": value},
                "input": value,
                "fingerprint": "asset:" + value,
            }

        else:  # 生成型上游：依赖某一次 run 的产物
            port = "image" if source_type == "image_gen" else "video"
            run_id = scheduled.get(source["id"])
            if run_id is None:
                run_id = _selected_run_id(graph_id, source)
            if run_id is None:
                succeeded = latest_succeeded(graph_id, source["id"])
                if succeeded is None:
                    return {}, {}, {}, False
                run_id = succeeded["id"]
            entry = {
                "depends": {"type": "run", "run_id": run_id, "node_id": source["id"]},
                "input": None,
                "fingerprint": f"run:{run_id}",
            }

        per_port.setdefault(port, []).append(entry)

    # 面板上传的参考图挂在节点数据上（不经画布节点/连线），并入 image 端口
    node_data = node.get("data") or {}
    for url in node_data.get("refUrls") or []:
        if not isinstance(url, str) or not url:
            continue
        per_port.setdefault("image", []).append(
            {
                "depends": {"type": "value", "value": url},
                "input": url,
                "fingerprint": "asset:" + url,
            }
        )

    depends_on: dict = {}
    inputs: dict = {}
    fingerprint_ids: dict = {}
    for port, entries in per_port.items():
        if len(entries) == 1:
            entry = entries[0]
            depends_on[port] = entry["depends"]
            if entry["depends"]["type"] == "value":
                inputs[port] = entry["input"]
            fingerprint_ids[port] = entry["fingerprint"]
        else:
            depends_on[port] = {
                "type": "multi",
                "items": [entry["depends"] for entry in entries],
            }
            inputs[port] = [entry["input"] for entry in entries]
            fingerprint_ids[port] = "multi:" + "|".join(
                entry["fingerprint"] for entry in entries
            )

    return depends_on, inputs, fingerprint_ids, True


def _insert_run(
    graph_id: int,
    node: dict,
    group_id: str | None,
    fingerprint: str,
    depends_on: dict,
    inputs: dict,
) -> dict:
    data = node.get("data") or {}
    return db.fetch_one(
        """
        INSERT INTO sv_node_run
          (graph_id, node_id, node_type, status, group_id, input_fingerprint,
           depends_on, inputs, params, prompt)
        VALUES (%s, %s, %s, 'pending', %s, %s, %s, %s, %s, %s)
        RETURNING *
        """,
        (
            graph_id,
            node["id"],
            node["type"],
            group_id,
            fingerprint,
            Jsonb(depends_on),
            Jsonb(inputs),
            Jsonb(data.get("params") or {}),
            effective_prompt(node),
        ),
    )


# ---------------------------------------------------------------- 建单入口
def create_single_run(graph_id: int, graph: dict, node_id: str, force: bool = False):
    """单节点生成。返回 (run, skipped)。"""
    validate_graph(graph)
    node = next((n for n in graph.get("nodes") or [] if n["id"] == node_id), None)
    if node is None:
        raise ApiError("NODE_NOT_FOUND", "节点不存在", 404)
    if node["type"] not in GENERATIVE_TYPES:
        raise ApiError("INVALID_NODE", "该节点没有生成能力", 400)

    # 同一节点已在排队/执行：直接复用现有任务，不再建新单
    active = active_run_for_node(node_id)
    if active is not None:
        return active, True

    depends_on, inputs, fingerprint_ids, ready = _resolve_upstream(graph_id, graph, node, {})
    if not ready:
        raise ApiError("UPSTREAM_NOT_READY", "上游节点还没有可用产物，请先生成上游", 409)

    fingerprint = build_fingerprint(node, fingerprint_ids)
    succeeded = latest_succeeded(graph_id, node_id)
    if succeeded and succeeded["input_fingerprint"] == fingerprint and not force:
        return succeeded, True

    run = _insert_run(graph_id, node, None, fingerprint, depends_on, inputs)
    return run, False


def plan_graph_run(graph_id: int, graph: dict, group_id: str) -> list[dict]:
    """整图执行：拓扑序建单，跳过输入未变化的节点。"""
    validate_graph(graph)
    node_by_id = {n["id"]: n for n in graph.get("nodes") or []}
    scheduled: dict[str, int] = {}
    created: list[dict] = []

    for node_id in topo_order(graph):
        node = node_by_id[node_id]
        if node["type"] not in GENERATIVE_TYPES:
            continue
        if active_run_for_node(node_id) is not None:
            continue

        depends_on, inputs, fingerprint_ids, ready = _resolve_upstream(
            graph_id, graph, node, scheduled
        )
        if not ready:
            continue

        fingerprint = build_fingerprint(node, fingerprint_ids)
        succeeded = latest_succeeded(graph_id, node_id)
        if succeeded and succeeded["input_fingerprint"] == fingerprint:
            continue

        run = _insert_run(graph_id, node, group_id, fingerprint, depends_on, inputs)
        scheduled[node_id] = run["id"]
        created.append({"node_id": node_id, "run_id": run["id"]})

    return created


# ---------------------------------------------------------------- Worker 侧
def pending_runs(limit: int) -> list[dict]:
    return db.fetch_all(
        """
        SELECT * FROM sv_node_run
        WHERE status = 'pending'
        ORDER BY id
        LIMIT %s
        """,
        (limit,),
    )


def claim_run(run_id: int) -> dict | None:
    # 同一节点已有执行中的任务时不允许再认领，保证节点级互斥
    return db.fetch_one(
        """
        UPDATE sv_node_run AS r
        SET status = 'running', started_at = now(), updated_at = now()
        WHERE r.id = %s AND r.status = 'pending'
          AND NOT EXISTS (
            SELECT 1 FROM sv_node_run o
            WHERE o.node_id = r.node_id AND o.status = 'running'
          )
        RETURNING r.*
        """,
        (run_id,),
    )


def mark_provider_submitted(run_id: int, task_id: str, next_poll_at: datetime) -> None:
    db.execute(
        """
        UPDATE sv_node_run
        SET provider = 'minimax', provider_task_id = %s, provider_status = 'queued',
            provider_detail = NULL, next_poll_at = %s, updated_at = now()
        WHERE id = %s AND status = 'running'
        """,
        (task_id, next_poll_at, run_id),
    )


def due_provider_runs(limit: int) -> list[dict]:
    return db.fetch_all(
        """
        SELECT * FROM sv_node_run
        WHERE status = 'running' AND provider = 'minimax'
          AND provider_task_id IS NOT NULL
          AND (next_poll_at IS NULL OR next_poll_at <= now())
        ORDER BY id
        LIMIT %s
        """,
        (limit,),
    )


def update_provider_task(
    run_id: int,
    status: str,
    detail: dict,
    next_poll_at: datetime | None,
) -> None:
    db.execute(
        """
        UPDATE sv_node_run
        SET provider_status = %s, provider_detail = %s,
            next_poll_at = %s, updated_at = now()
        WHERE id = %s AND status = 'running'
        """,
        (status, Jsonb(detail), next_poll_at, run_id),
    )


def finish_run(
    run_id: int,
    status: str,
    output: dict | None = None,
    error: str | None = None,
    elapsed_ms: int | None = None,
) -> None:
    # 已被取消/结束的任务不再被迟到的执行结果覆盖
    db.execute(
        """
        UPDATE sv_node_run
        SET status = %s, output = %s, error = %s, elapsed_ms = %s,
            next_poll_at = NULL, finished_at = now(), updated_at = now()
        WHERE id = %s AND status IN ('pending', 'running')
        """,
        (status, Jsonb(output) if output is not None else None, error, elapsed_ms, run_id),
    )


def cancel_active_run(graph_id: int, node_id: str) -> dict:
    """取消节点当前排队/执行中的任务；供应商侧任务尽力而为不阻塞。"""
    row = db.fetch_one(
        """
        UPDATE sv_node_run
        SET status = 'canceled', error = NULL, next_poll_at = NULL,
            finished_at = now(), updated_at = now()
        WHERE graph_id = %s AND node_id = %s AND status IN ('pending', 'running')
        RETURNING id
        """,
        (graph_id, node_id),
    )
    return {"canceled_run_id": row["id"] if row else None}


def _resolve_one(dep: dict):
    if dep.get("type") == "value":
        return dep.get("value")
    upstream = get_run(int(dep["run_id"]))
    if upstream is None:
        raise ApiError("UPSTREAM_NOT_READY", f"上游任务 {dep['run_id']} 不存在", 409)
    if upstream["status"] != "succeeded":
        raise ApiError("UPSTREAM_NOT_READY", "上游任务尚未完成", 409)
    output = upstream.get("output") or {}
    return output.get("url")


def resolve_run_inputs(run: dict) -> dict:
    """执行前把依赖解析成真实值，依赖未就绪时抛 ApiError。multi 端口返回列表。"""
    resolved: dict = {}
    for port, dep in (run.get("depends_on") or {}).items():
        if dep.get("type") == "multi":
            resolved[port] = [_resolve_one(item) for item in dep.get("items") or []]
        else:
            resolved[port] = _resolve_one(dep)
    return resolved


def fail_stale_runs(seconds: int) -> int:
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=seconds)
    return db.execute(
        """
        UPDATE sv_node_run
        SET status = 'failed', error = '任务中断（worker 重启或超时）',
            finished_at = now(), updated_at = now()
        WHERE status = 'running' AND started_at < %s
          AND provider_task_id IS NULL
        """,
        (cutoff,),
    )
