"""节点类型注册表接口"""
from fastapi import APIRouter

from ..services.node_specs import NODE_SPECS

router = APIRouter(prefix="/api", tags=["node-types"])


@router.get("/node-types")
def list_node_types() -> dict:
    return {"items": NODE_SPECS}
