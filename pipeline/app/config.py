"""流水线独立配置。

- 不 import 现有工程 `app.*`；所有路径 / 地址 / 阈值在此集中。
- 方舟 LLM 凭证只读 `ai-writer/.env` 的 `DOUBAO_*`，不在本项目另存明文 Key。
- 环境变量优先级：进程环境 > `pipeline/.env` > `ai-writer/.env`（仅 DOUBAO_*）。
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PIPELINE_ROOT = Path(__file__).resolve().parent.parent
MEDIA_ROOT = PIPELINE_ROOT / "media"
DEFAULT_AIWRITER_ENV = Path.home() / "PycharmProjects" / "ai-writer" / ".env"


def _parse_dotenv(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        out[key.strip()] = value.strip().strip("'\"")
    return out


def _load_env_file(path: Path) -> None:
    """加载 .env，不覆盖已有进程环境变量。"""
    for key, value in _parse_dotenv(path).items():
        os.environ.setdefault(key, value)


@dataclass
class Settings:
    # ---- 路径 ----
    pipeline_root: Path = PIPELINE_ROOT
    media_root: Path = MEDIA_ROOT

    # ---- PostgreSQL ----
    pg_dsn: str = "postgresql://postgres:123456@127.0.0.1:5432/short-video"
    pg_pool_min: int = 2
    pg_pool_max: int = 10

    # ---- Temporal ----
    temporal_address: str = "127.0.0.1:7233"
    temporal_namespace: str = "default"
    temporal_task_queue: str = "pipeline-task-queue"

    # ---- 素材存储 asset-store ----
    asset_store_base: str = "http://127.0.0.1:8083"
    asset_prefix: str = "pipeline/"
    asset_timeout: int = 120

    # ---- 方舟 LLM（凭证来自 ai-writer/.env）----
    aiwriter_env_path: Path = DEFAULT_AIWRITER_ENV
    ark_base_url: str = "https://ark.cn-beijing.volces.com/api/v3"
    ark_api_key: str = ""
    ark_model: str = "doubao-seed-2-0-mini-260428"
    llm_timeout: int = 120
    llm_max_retries: int = 2

    # ---- 生图 / 看图审核服务（懒启动，互斥见 ToolRunner，同属 image 组）----
    flux_base: str = "http://127.0.0.1:8000"
    qwen_image_base: str = "http://127.0.0.1:50011"
    qwen_vl_base: str = "http://127.0.0.1:50021"
    image_provider: str = "flux"          # flux / qwen
    image_timeout: int = 600
    image_steps: int = 4
    image_start_wait: int = 120
    char_size: str = "480x640"
    scene_size: str = "640x480"
    comp_size: str = "640x480"

    # ---- 审核 ----
    review_enabled: bool = True           # false 时跳过 VL 审核，候选图自动通过
    review_max_retries: int = 3
    vl_model: str = "qwen-vl"

    # ---- 火山 TTS（经 video-cutter 阻塞代理，云端，不占本机模型内存）----
    tts_proxy_base: str = "http://127.0.0.1:8026"
    tts_timeout: int = 300
    tts_sample_rate: int = 24000
    tts_speech_rate: int = 0
    tts_loudness_rate: int = 0
    tts_voice_fallback: bool = True       # 主音色失败时换默认音色兜底
    default_voice_male: str = "zh_male_m191_uranus_bigtts"
    default_voice_female: str = "zh_female_xiaohe_uranus_bigtts"
    default_voice_neutral: str = "zh_female_vv_uranus_bigtts"
    # 无台词镜头默认时长（秒），与设计 §7.6 表格 1.5–2.5s 对齐
    silent_shot_duration: float = 2.0

    # ---- 媒体 ----
    ffmpeg_bin: str = "/Users/liuquan/.local/bin/ffmpeg"
    ffprobe_bin: str = "/Users/liuquan/.local/bin/ffprobe"
    ffmpeg_timeout: int = 180

    # ---- 阈值 ----
    pre_roll: float = 0.3
    post_roll: float = 0.3
    log_level: str = "INFO"

    # ---- 模型工作目录（ToolRunner 探活 / 自启用）----
    flux_home: str = str(Path.home() / "tools" / "Flux2Klein")
    qwen_image_home: str = str(Path.home() / "tools" / "qwen-image2.1")
    rembg_venv_python: str = str(Path.home() / "tools" / "rembg" / ".venv" / "bin" / "python")
    rembg_model: str = "birefnet-general"
    rembg_model_dir: str = str(Path.home() / "tools" / "rembg" / "models")
    musetalk_conda_python: str = "/Users/liuquan/miniconda3/envs/musetalk-mlx/bin/python"
    musetalk_weights_dir: str = str(Path.home() / "tools" / "musetalk-mlx" / "weights-mlx")
    # ---- Phase 5 抠图 / 唇同步 ----
    lip_sync_enabled: bool = True
    base_video_fps: int = 25
    lipsync_timeout: int = 3600
    matting_timeout: int = 180
    # FLP 备用引擎（本期默认不启用，仅口型后备）
    flp_base: str = "http://127.0.0.1:9871"
    # 是否把 rembg 人物包围盒当作 MuseTalk 固定人脸裁切框；默认关闭，
    # 交 DWPose 关键点逐帧检测紧人脸框（rembg 盒是整个人物级，不是人脸级）。
    lipsync_use_person_bbox: bool = False
    # 严格人工卡点：抠图 → 人脸框 → 裁脸 → 口型视频，每步产物先挂起待人工
    # 通过才解锁下一步；口型视频必须人工点“生成”才跑。false 时退回旧的自动
    # 一口气跑完链路（中间产物自动通过），便于本地快速联调。
    human_review_gates: bool = True

    # ---- Phase 7 最终渲染 ----
    render_width: int = 640
    render_height: int = 480
    subtitle_enabled: bool = True
    subtitle_font: str = "/System/Library/Fonts/STHeiti Medium.ttc"
    subtitle_fontsize: int = 20
    subtitle_color: str = "white"
    subtitle_outlinecolor: str = "black@0.8"
    subtitle_margin_v: int = 28
    bgm_enabled: bool = False
    bgm_path: str = ""
    bgm_volume: float = 0.15

    extras: dict = field(default_factory=dict)


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None or value == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on", "y")


def _env_float(name: str, default: float) -> float:
    value = os.environ.get(name)
    try:
        return float(value) if value not in (None, "") else default
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    value = os.environ.get(name)
    try:
        return int(value) if value not in (None, "") else default
    except ValueError:
        return default


def load_settings() -> Settings:
    # 1) 本模块 .env
    _load_env_file(PIPELINE_ROOT / ".env")
    # 2) ai-writer .env 仅补 DOUBAO_*（不覆盖进程/本模块已设值）
    aiwriter = _parse_dotenv(DEFAULT_AIWRITER_ENV)
    for key in ("DOUBAO_BASE_URL", "DOUBAO_API_KEY", "DOUBAO_DEFAULT_MODEL"):
        if key in aiwriter:
            os.environ.setdefault(key, aiwriter[key])

    settings = Settings(
        pg_dsn=_env("PG_DSN", Settings.pg_dsn),
        temporal_address=_env("TEMPORAL_ADDRESS", Settings.temporal_address),
        temporal_namespace=_env("TEMPORAL_NAMESPACE", Settings.temporal_namespace),
        temporal_task_queue=_env("TEMPORAL_TASK_QUEUE", Settings.temporal_task_queue),
        asset_store_base=_env("ASSET_STORE_BASE", Settings.asset_store_base).rstrip("/"),
        asset_prefix=_env("ASSET_UPLOAD_PREFIX", Settings.asset_prefix),
        ark_base_url=_env("DOUBAO_BASE_URL", Settings.ark_base_url).rstrip("/"),
        ark_api_key=_env("DOUBAO_API_KEY", ""),
        ark_model=_env("DOUBAO_DEFAULT_MODEL", Settings.ark_model),
        flux_base=_env("FLUX_API_BASE", Settings.flux_base).rstrip("/"),
        qwen_image_base=_env("IMAGE_API_BASE", Settings.qwen_image_base).rstrip("/"),
        qwen_vl_base=_env("VL_API_BASE", Settings.qwen_vl_base).rstrip("/"),
        image_provider=_env("IMAGE_PROVIDER", Settings.image_provider),
        char_size=_env("CHAR_SIZE", Settings.char_size),
        scene_size=_env("SCENE_SIZE", Settings.scene_size),
        comp_size=_env("COMP_SIZE", Settings.comp_size),
        review_enabled=_env_bool("REVIEW_ENABLED", Settings.review_enabled),
        tts_proxy_base=_env("TTS_PROXY_BASE", Settings.tts_proxy_base).rstrip("/"),
        tts_voice_fallback=_env_bool("TTS_VOICE_FALLBACK", Settings.tts_voice_fallback),
        default_voice_male=_env("DEFAULT_VOICE_MALE", Settings.default_voice_male),
        default_voice_female=_env("DEFAULT_VOICE_FEMALE", Settings.default_voice_female),
        default_voice_neutral=_env("DEFAULT_VOICE_NEUTRAL", Settings.default_voice_neutral),
        lip_sync_enabled=_env_bool("LIP_SYNC_ENABLED", Settings.lip_sync_enabled),
        lipsync_use_person_bbox=_env_bool("LIPSYNC_USE_PERSON_BBOX", Settings.lipsync_use_person_bbox),
        human_review_gates=_env_bool("HUMAN_REVIEW_GATES", Settings.human_review_gates),
        base_video_fps=_env_int("BASE_VIDEO_FPS", Settings.base_video_fps),
        matting_timeout=_env_int("MATTING_TIMEOUT", Settings.matting_timeout),
        lipsync_timeout=_env_int("LIPSYNC_TIMEOUT", Settings.lipsync_timeout),
        rembg_model=_env("REMBG_MODEL", Settings.rembg_model),
        pre_roll=_env_float("PRE_ROLL", Settings.pre_roll),
        post_roll=_env_float("POST_ROLL", Settings.post_roll),
        flux_home=_env("FLUX_SERVICE_HOME", Settings.flux_home),
        qwen_image_home=_env("IMAGE_SERVICE_HOME", Settings.qwen_image_home),
        render_width=_env_int("RENDER_WIDTH", Settings.render_width),
        render_height=_env_int("RENDER_HEIGHT", Settings.render_height),
        subtitle_enabled=_env_bool("SUBTITLE_ENABLED", Settings.subtitle_enabled),
        subtitle_font=_env("SUBTITLE_FONT", Settings.subtitle_font),
        subtitle_fontsize=_env_int("SUBTITLE_FONTSIZE", Settings.subtitle_fontsize),
        bgm_enabled=_env_bool("BGM_ENABLED", Settings.bgm_enabled),
        bgm_path=_env("BGM_PATH", Settings.bgm_path),
        log_level=_env("LOG_LEVEL", Settings.log_level),
    )
    settings.media_root.mkdir(parents=True, exist_ok=True)
    return settings


settings = load_settings()
