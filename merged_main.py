"""单端口合并入口：老画布后端（包 `app`）与 v5 故事管线（以别名 `pipeline_app` 加载）同进程。

两侧包名都叫 `app`，所以管线不能用常规 import，这里用 importlib 以别名加载。
分发规则：先查老应用自己的路由（/api/graphs、/api/runs、/editor 等），命中走老应用；
其余（/、/health、/studio、/media、/api/pipeline 等）全部交给管线应用，`/` 是管线站点首页。

启动（项目根目录）：../.venv/bin/uvicorn merged_main:app --port 8010
"""
from __future__ import annotations

import importlib
import importlib.util
import sys
from pathlib import Path

from starlette.routing import Match

ROOT = Path(__file__).resolve().parent

_spec = importlib.util.spec_from_file_location(
    "pipeline_app",
    ROOT / "pipeline" / "app" / "__init__.py",
    submodule_search_locations=[str(ROOT / "pipeline" / "app")],
)
_pkg = importlib.util.module_from_spec(_spec)
sys.modules["pipeline_app"] = _pkg
_spec.loader.exec_module(_pkg)

pipeline_main = importlib.import_module("pipeline_app.main")
pipeline_app = pipeline_main.app

from app.main import app as canvas_app  # noqa: E402


def _matches_canvas(scope) -> bool:
    for route in canvas_app.router.routes:
        match, _ = route.matches(scope)
        if match == Match.FULL:
            return True
    return False


class MergedApp:
    def __init__(self, canvas, pipeline):
        self.canvas = canvas
        self.pipeline = pipeline

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            await self._lifespan(receive, send)
        elif _matches_canvas(scope):
            await self.canvas(scope, receive, send)
        else:
            await self.pipeline(scope, receive, send)

    async def _lifespan(self, receive, send):
        message = await receive()
        if message["type"] != "lifespan.startup":
            return
        try:
            from app import db

            db.init_pool()
            db.init_schema()
            pipeline_main._startup()
        except Exception as exc:
            await send({"type": "lifespan.startup.failed", "message": f"{type(exc).__name__}: {exc}"})
            return
        await send({"type": "lifespan.startup.complete"})
        await receive()
        try:
            pipeline_main._shutdown()
        finally:
            await send({"type": "lifespan.shutdown.complete"})


app = MergedApp(canvas_app, pipeline_app)
