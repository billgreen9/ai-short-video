"""流水线 FastAPI 入口（独立进程；Temporal Worker 为另一独立进程）。

启动（在 `pipeline/` 目录下）：`../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8012`
"""
from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .common.errors import PipelineError
from .config import settings
from .db.base import init_db

logging.basicConfig(
    level=getattr(logging, settings.log_level, logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

app = FastAPI(title="ai-short-video pipeline", version="0.1.0")


@app.on_event("startup")
def _startup() -> None:
    init_db()


@app.exception_handler(PipelineError)
async def _pipeline_error(_: Request, exc: PipelineError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.http_status,
        content={"code": exc.code, "message": exc.message, "detail": exc.detail},
    )


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "temporal_task_queue": settings.temporal_task_queue}


from .api.routes import router as pipeline_router  # noqa: E402

app.include_router(pipeline_router)

# 独立开发静态页（D13）
_web_dir = Path(__file__).parent / "web"
_web_dir.mkdir(exist_ok=True)
app.mount("/dev", StaticFiles(directory=str(_web_dir), html=True), name="dev-web")

# 本地中转素材（asset-store 不可用时的回退直出）
_media_dir = settings.media_root
_media_dir.mkdir(parents=True, exist_ok=True)
app.mount("/media", StaticFiles(directory=str(_media_dir)), name="media")
