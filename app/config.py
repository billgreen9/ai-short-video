"""全局配置"""
import os

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC_DIR = os.path.join(PROJECT_ROOT, "static")
EDITOR_DIR = os.path.join(STATIC_DIR, "editor")
TMP_DIR = os.path.join(PROJECT_ROOT, "tmp")
SQL_DIR = os.path.join(PROJECT_ROOT, "sql")


def _load_dotenv(path: str) -> None:
    """极简 .env 加载：不覆盖已有环境变量"""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("'\""))


_load_dotenv(os.path.join(PROJECT_ROOT, ".env"))

# 后端端口（前端 dev 为 8011，见 editor/vite.config.ts）
PORT = int(os.environ.get("PORT", "8010"))

# ---- PostgreSQL：short-video 库（与 video-cutter 共用，表统一 sv_ 前缀）----
PG_DSN = os.environ.get(
    "PG_DSN", "postgresql://postgres:123456@127.0.0.1:5432/short-video"
)
PG_POOL_MIN = int(os.environ.get("PG_POOL_MIN", "2"))
PG_POOL_MAX = int(os.environ.get("PG_POOL_MAX", "12"))

# ---- Redis：仅用于 provider 并发信号量 ----
REDIS_URL = os.environ.get("REDIS_URL", "redis://127.0.0.1:6379/0")

# ---- 素材存储：asset-store（/Users/liuquan/GoProjects/asset-store）----
ASSET_STORE_BASE = os.environ.get("ASSET_STORE_BASE", "http://127.0.0.1:8083").rstrip("/")
ASSET_UPLOAD_PREFIX = os.environ.get("ASSET_UPLOAD_PREFIX", "canvas/")
ASSET_UPLOAD_TIMEOUT = int(os.environ.get("ASSET_UPLOAD_TIMEOUT", "120"))

# ---- 本机图片推理服务（qwen-image2.1 代理，默认返回 PNG 流）----
IMAGE_API_BASE = os.environ.get("IMAGE_API_BASE", "http://127.0.0.1:50011").rstrip("/")
IMAGE_API_TIMEOUT = int(os.environ.get("IMAGE_API_TIMEOUT", "600"))
IMAGE_AUTO_START = os.environ.get("IMAGE_AUTO_START", "1") == "1"
IMAGE_SERVICE_HOME = os.environ.get(
    "IMAGE_SERVICE_HOME", os.path.expanduser("~/tools/qwen-image2.1")
)
IMAGE_START_WAIT = int(os.environ.get("IMAGE_START_WAIT", "240"))
# 本地 generations 端点不传 steps 会 500，这里兜底一个默认推理步数
IMAGE_STEPS = int(os.environ.get("IMAGE_STEPS", "8"))

# ---- 媒体处理 ----
FFMPEG_BIN = os.environ.get("FFMPEG_BIN", "/Users/liuquan/.local/bin/ffmpeg")
FFPROBE_BIN = os.environ.get("FFPROBE_BIN", "/Users/liuquan/.local/bin/ffprobe")
FFMPEG_TIMEOUT = int(os.environ.get("FFMPEG_TIMEOUT", "180"))

# ---- 本机 FLUX 服务（FLUX.2 klein，flux 视频引擎用它生成目标帧）----
FLUX_API_BASE = os.environ.get("FLUX_API_BASE", "http://127.0.0.1:8000").rstrip("/")
FLUX_API_TIMEOUT = int(os.environ.get("FLUX_API_TIMEOUT", "300"))
FLUX_AUTO_START = os.environ.get("FLUX_AUTO_START", "1") == "1"
FLUX_SERVICE_HOME = os.environ.get(
    "FLUX_SERVICE_HOME", os.path.expanduser("~/tools/Flux2Klein")
)
FLUX_START_WAIT = int(os.environ.get("FLUX_START_WAIT", "240"))

# ---- 火山方舟（视频生成 Seedance，异步任务）----
ARK_API_KEY = os.environ.get("ARK_API_KEY", "")
ARK_BASE_URL = os.environ.get(
    "ARK_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3"
).rstrip("/")
ARK_VIDEO_MODEL = os.environ.get("ARK_VIDEO_MODEL", "doubao-seedance-1-0-pro-250528")
ARK_VIDEO_TIMEOUT = int(os.environ.get("ARK_VIDEO_TIMEOUT", "900"))
ARK_VIDEO_POLL_SECONDS = float(os.environ.get("ARK_VIDEO_POLL_SECONDS", "3"))
# 火山方舟图片生成（Seedream）
ARK_IMAGE_MODEL = os.environ.get("ARK_IMAGE_MODEL", "doubao-seedream-5-0-lite-260128")
ARK_IMAGE_TIMEOUT = int(os.environ.get("ARK_IMAGE_TIMEOUT", "600"))
ARK_IMAGE_MAX_REFS = int(os.environ.get("ARK_IMAGE_MAX_REFS", "10"))

# ---- 火山方舟提示词翻译（flux 引擎要求英文提示词）----
ARK_PROMPT_API_KEY = os.environ.get("ARK_PROMPT_API_KEY", "") or ARK_API_KEY
ARK_PROMPT_MODEL = os.environ.get("ARK_PROMPT_MODEL", "doubao-seed-2-1-pro-260915")
ARK_PROMPT_TIMEOUT = int(os.environ.get("ARK_PROMPT_TIMEOUT", "60"))

# ---- MiniMax H3（官方异步视频生成接口）----
MINIMAX_API_KEY = os.environ.get("MINIMAX_API_KEY", "")
MINIMAX_BASE_URL = os.environ.get("MINIMAX_BASE_URL", "https://api.minimax.cn").rstrip("/")
MINIMAX_VIDEO_MODEL = os.environ.get("MINIMAX_VIDEO_MODEL", "MiniMax-H3")
MINIMAX_VIDEO_TIMEOUT = int(os.environ.get("MINIMAX_VIDEO_TIMEOUT", "3600"))
MINIMAX_VIDEO_POLL_SECONDS = float(os.environ.get("MINIMAX_VIDEO_POLL_SECONDS", "10"))
# ---- MiniMax H3-Image（同步图片生成接口）----
MINIMAX_IMAGE_MODEL = os.environ.get("MINIMAX_IMAGE_MODEL", "MiniMax-H3-Image")
MINIMAX_IMAGE_TIMEOUT = int(os.environ.get("MINIMAX_IMAGE_TIMEOUT", "600"))
MINIMAX_IMAGE_MAX_REFS = int(os.environ.get("MINIMAX_IMAGE_MAX_REFS", "16"))

# ---- 执行引擎 ----
# 并发分组上限：本地模型（flux/qwen 图片与 flux 视频引擎）共用一个槽位；
# 外部供应商每家一个并发；ffmpeg 本机合成独立成组。
NODE_CONCURRENCY = {
    "local_image": int(os.environ.get("CONCURRENCY_LOCAL_IMAGE", "1")),
    "minimax": int(os.environ.get("CONCURRENCY_MINIMAX", "1")),
    "volcano": int(os.environ.get("CONCURRENCY_VOLCANO", "1")),
    "ffmpeg": int(os.environ.get("CONCURRENCY_FFMPEG", "1")),
}
# worker 线程池大小（>= 各分组上限之和即可）
WORKER_MAX_WORKERS = int(os.environ.get("WORKER_MAX_WORKERS", "6"))
SEM_KEY_PREFIX = "sv:sem:"
SEM_TTL_SECONDS = int(os.environ.get("SEM_TTL_SECONDS", "7200"))
WORKER_POLL_SECONDS = float(os.environ.get("WORKER_POLL_SECONDS", "1.0"))
WORKER_BATCH = int(os.environ.get("WORKER_BATCH", "20"))
# running 超过该时长视为任务中断
RUN_STALE_SECONDS = int(os.environ.get("RUN_STALE_SECONDS", "1800"))

# ---- SSE ----
SSE_POLL_SECONDS = float(os.environ.get("SSE_POLL_SECONDS", "1.0"))
SSE_HEARTBEAT_SECONDS = int(os.environ.get("SSE_HEARTBEAT_SECONDS", "15"))

# ---- 上传 ----
MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "200"))

for _d in (STATIC_DIR, EDITOR_DIR, TMP_DIR):
    os.makedirs(_d, exist_ok=True)
