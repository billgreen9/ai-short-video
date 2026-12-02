"""请求/响应模型"""
from pydantic import BaseModel, Field


class GraphNode(BaseModel):
    id: str
    type: str
    position: dict
    size: dict | None = None
    data: dict = Field(default_factory=dict)


class GraphEdge(BaseModel):
    id: str
    source: str
    sourcePort: str
    target: str
    targetPort: str


class GraphJSON(BaseModel):
    version: int = 1
    viewport: dict = Field(default_factory=lambda: {"x": 0, "y": 0, "zoom": 1})
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)


class CreateGraphRequest(BaseModel):
    title: str = "未命名画布"


class PatchGraphRequest(BaseModel):
    title: str | None = None


class SaveGraphRequest(BaseModel):
    revision: int
    graph: GraphJSON


class RunNodeRequest(BaseModel):
    force: bool = False


class PurgeFilesRequest(BaseModel):
    asset_urls: list[str] = Field(default_factory=list)
