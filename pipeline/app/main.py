"""流水线 FastAPI 入口（v5：DB 状态机 + 串行队列，无 Temporal）。

启动（在 `pipeline/` 目录下）：`../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8012`
worker 默认随进程起线程（PIPELINE_WORKER=1）；多实例部署时置 0，另起
`../.venv/bin/python -m app.worker` 单独消费队列。
"""
from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .common.errors import PipelineError
from .config import settings
from .db.base import init_db

logging.basicConfig(
    level=getattr(logging, settings.log_level, logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

log = logging.getLogger(__name__)

app = FastAPI(title="ai-short-video pipeline", version="0.5.0")
_worker_threads: tuple = ()


@app.on_event("startup")
def _startup() -> None:
    global _worker_threads
    init_db()
    if settings.worker_in_process:
        from .worker import start_worker

        _worker_threads = start_worker()


@app.on_event("shutdown")
def _shutdown() -> None:
    if _worker_threads:
        from .worker import stop_worker

        stop_worker(_worker_threads)


@app.exception_handler(PipelineError)
async def _pipeline_error(_: Request, exc: PipelineError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.http_status,
        content={"code": exc.code, "message": exc.message, "detail": exc.detail},
    )


@app.get("/")
def home() -> FileResponse:
    """站点首页（功能主页）。/studio/ 才是故事工作台，两者互不跳转。"""
    return FileResponse(_studio_dir / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "video_target": settings.video_target,
        "sizes": settings.size_plan,
        "worker_in_process": settings.worker_in_process,
        "worker_groups": settings.worker_groups,
    }


from .api.routes import router as pipeline_router  # noqa: E402

app.include_router(pipeline_router)

# 独立开发静态页（D13）
_web_dir = Path(__file__).parent / "web"
_web_dir.mkdir(exist_ok=True)
app.mount("/dev", StaticFiles(directory=str(_web_dir), html=True), name="dev-web")

# v5 工作台（React 构建产物，webapp/ 里 npm run build 输出到这里）
_studio_dir = Path(__file__).parent / "studio"
_studio_dir.mkdir(exist_ok=True)
app.mount("/studio", StaticFiles(directory=str(_studio_dir), html=True), name="studio")

# 本地中转素材（asset-store 不可用时的回退直出）
_media_dir = settings.media_root
_media_dir.mkdir(parents=True, exist_ok=True)
app.mount("/media", StaticFiles(directory=str(_media_dir)), name="media")
