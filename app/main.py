"""FastAPI 入口"""
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import config, db
from .api import ai, assets, graphs, node_types, prompts, runs
from .errors import ApiError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):  # noqa: ARG001
    db.init_pool()
    db.init_schema()
    yield
    log.info("服务已停止")


app = FastAPI(title="AI 短视频节点画布", lifespan=lifespan)


@app.exception_handler(ApiError)
async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:  # noqa: ARG001
    return JSONResponse(status_code=exc.status, content={"code": exc.code, "message": exc.message})


# 开发期默认走 Vite 代理（同源），只有显式开启时才启用 CORS
if os.environ.get("ALLOW_DEV_CORS") == "1":
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:8011", "http://127.0.0.1:8011"],
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
        allow_credentials=False,
    )

app.include_router(node_types.router)
app.include_router(graphs.router)
app.include_router(runs.router)
app.include_router(assets.router)
app.include_router(prompts.router)
app.include_router(ai.router)


@app.get("/api/health")
def health() -> dict:
    db.fetch_one("SELECT 1 AS ok")
    return {"ok": True, "port": config.PORT}


@app.get("/")
def root() -> RedirectResponse:
    # 旧画布编辑器已下线，主页入口统一跳到 v5 站点首页（/studio/ 才是故事工作台）
    return RedirectResponse(os.environ.get("STUDIO_HOME_URL", "http://127.0.0.1:8012/"))


# 前端构建产物（npm run build 输出到 static/editor）
# 始终挂载：uvicorn --reload 只监听 app 目录，前端后构建完成时不必重启后端也能访问
if not os.path.exists(os.path.join(config.EDITOR_DIR, "index.html")):
    log.warning("未找到前端产物 %s，/editor 将在构建完成后自动可用", config.EDITOR_DIR)
app.mount(
    "/editor",
    StaticFiles(directory=config.EDITOR_DIR, html=True, check_dir=False),
    name="editor",
)
