"""图结构校验、拓扑排序、脏节点指纹"""
import hashlib
import json

from ..errors import ApiError
from .node_specs import SPEC_BY_TYPE


def _edge_key(edge: dict) -> tuple[str, str]:
    return edge.get("source"), edge.get("target")


def validate_graph(graph: dict) -> None:
    nodes = graph.get("nodes") or []
    edges = graph.get("edges") or []

    node_ids: set[str] = set()
    for node in nodes:
        node_id = node.get("id")
        if not node_id or node_id in node_ids:
            raise ApiError("INVALID_GRAPH", f"节点 id 缺失或重复: {node_id}")
        spec = SPEC_BY_TYPE.get(node.get("type"))
        if spec is None:
            raise ApiError("INVALID_GRAPH", f"未知节点类型: {node.get('type')}")
        pos = node.get("position") or {}
        if not isinstance(pos.get("x"), (int, float)) or not isinstance(pos.get("y"), (int, float)):
            raise ApiError("INVALID_GRAPH", f"节点 {node_id} 坐标非法")
        node_ids.add(node_id)

    node_by_id = {n["id"]: n for n in nodes}

    # 每个 (target, port) 的入边计数，用于 maxEdges 校验
    incoming_count: dict[tuple[str, str], int] = {}
    edge_ids: set[str] = set()
    for edge in edges:
        edge_id = edge.get("id")
        if not edge_id or edge_id in edge_ids:
            raise ApiError("INVALID_GRAPH", f"连线 id 缺失或重复: {edge_id}")
        edge_ids.add(edge_id)

        source = node_by_id.get(edge.get("source"))
        target = node_by_id.get(edge.get("target"))
        if source is None or target is None:
            raise ApiError("INVALID_EDGE", "连线的起点或终点节点不存在")

        source_spec = SPEC_BY_TYPE[source["type"]]
        target_spec = SPEC_BY_TYPE[target["type"]]

        out_port = next(
            (p for p in source_spec["outputs"] if p["port"] == edge.get("sourcePort")), None
        )
        in_port = next(
            (p for p in target_spec["inputs"] if p["port"] == edge.get("targetPort")), None
        )
        if out_port is None:
            raise ApiError("INVALID_EDGE", f"节点 {source['id']} 没有输出端口 {edge.get('sourcePort')}")
        if in_port is None:
            raise ApiError("INVALID_EDGE", f"节点 {target['id']} 没有输入端口 {edge.get('targetPort')}")
        # any 是通配输入（文本补提示词、图片/视频做参考都走它）
        if out_port["type"] != in_port["type"] and in_port["type"] != "any":
            raise ApiError(
                "INVALID_EDGE",
                f"{source_spec['label']} 的 {out_port['type']} 不能连到 "
                f"{target_spec['label']} 的 {in_port['type']} 输入",
            )

        key = (target["id"], in_port["port"])
        incoming_count[key] = incoming_count.get(key, 0) + 1
        if incoming_count[key] > int(in_port.get("maxEdges", 1)):
            raise ApiError(
                "INVALID_EDGE",
                f"节点 {target['id']} 的 {in_port['label']} 端口只允许一条入边",
            )

    # 环检测（Kahn）
    indegree = {nid: 0 for nid in node_ids}
    adjacency: dict[str, list[str]] = {nid: [] for nid in node_ids}
    for edge in edges:
        adjacency[edge["source"]].append(edge["target"])
        indegree[edge["target"]] += 1

    queue = [nid for nid, deg in indegree.items() if deg == 0]
    visited = 0
    while queue:
        current = queue.pop()
        visited += 1
        for nxt in adjacency[current]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)
    if visited != len(node_ids):
        raise ApiError("CYCLE_DETECTED", "节点图存在环路，无法执行")


def topo_order(graph: dict) -> list[str]:
    nodes = graph.get("nodes") or []
    edges = graph.get("edges") or []
    indegree = {n["id"]: 0 for n in nodes}
    adjacency: dict[str, list[str]] = {n["id"]: [] for n in nodes}
    for edge in edges:
        adjacency[edge["source"]].append(edge["target"])
        indegree[edge["target"]] += 1

    queue = [nid for nid, deg in indegree.items() if deg == 0]
    order: list[str] = []
    while queue:
        current = queue.pop(0)
        order.append(current)
        for nxt in adjacency[current]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)
    return order


def needs_english_prompt(node_type: str, data: dict) -> bool:
    """flux 引擎只认英文提示词；其他模型都支持中文。"""
    params = data.get("params") or {}
    if node_type == "image_gen":
        return str(params.get("model") or "flux") == "flux"
    if node_type == "video_gen":
        return str(params.get("engine") or "") == "flux"
    return False


def effective_prompt(node: dict) -> str:
    """生成用提示词：flux 用英文层；支持中文的模型优先用中文编辑稿。"""
    data = node.get("data") or {}
    en = str(data.get("prompt") or "").strip()
    zh = str(data.get("promptZh") or "").strip()
    if not needs_english_prompt(str(node.get("type") or ""), data) and zh:
        return zh
    return en or zh


def build_fingerprint(node: dict, upstream_run_ids: dict[str, int]) -> str:
    """节点 + 参数 + 提示词 + 实际使用的上游 run id，任一变化即视为脏节点。"""
    data = node.get("data") or {}
    payload = {
        "type": node.get("type"),
        "prompt": effective_prompt(node),
        "params": data.get("params") or {},
        "asset": data.get("assetUrl") or "",
        "upstream": {port: str(run_id) for port, run_id in sorted(upstream_run_ids.items())},
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
