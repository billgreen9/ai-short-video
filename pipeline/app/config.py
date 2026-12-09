"""流水线独立配置。

- 不 import 现有工程 `app.*`；所有路径 / 地址 / 阈值在此集中。
- 方舟 LLM 凭证只读 `ai-writer/.env` 的 `DOUBAO_*`，不在本项目另存明文 Key。
- 环境变量优先级：进程环境 > `pipeline/.env` > `ai-writer/.env`（仅 DOUBAO_*）。
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PIPELINE_ROOT = Path(__file__).resolve().parent.parent
MEDIA_ROOT = PIPELINE_ROOT / "media"
DEFAULT_AIWRITER_ENV = Path.home() / "PycharmProjects" / "ai-writer" / ".env"

# 生图跑在本机，尺寸直接决定耗时与内存。统一由「目标成片尺寸」反推各阶段尺寸：
# 只允许 16 对齐放大（生成端）+ 偶数对齐裁切（裁剪端），保证全链路不 upscale。
IMAGE_ALIGN = 16          # 生图尺寸对齐
CROP_ALIGN = 8            # 从已有像素裁剪的对齐（只需偶数，取 8 更整齐）
CHAR_ASPECT = (3, 4)      # 角色定妆图：半身竖构图
BUST_ASPECT = (3, 4)      # 胸像：从融合图裁出的说话区域

# 各阶段相对「融合图长边」的比例
CHAR_RATIO = 0.75         # 角色图长边 = 0.75F（只作参考图，可降到 0.5 提速）
BUST_RATIO = 0.60         # 胸像长边 = 0.60F（不增生图耗时，只影响嘴部像素量）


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


def _align_up(value: float, align: int = IMAGE_ALIGN) -> int:
    """取「接近且不小于比例值」的 align 倍数。"""
    return max(align, int(-(-value // align) * align))


def _align_down(value: float, align: int = IMAGE_ALIGN) -> int:
    return max(align, int(value // align) * align)


def parse_size(value: str) -> tuple[int, int]:
    """'360x640' / '360×640' / '9:16' → (w, h)。"""
    parts = [p for p in re.split(r"[x×:]", str(value).strip().lower()) if p]
    if len(parts) < 2:
        raise ValueError(f"非法尺寸/比例: {value}")
    w, h = int(float(parts[0])), int(float(parts[1]))
    if w <= 0 or h <= 0:
        raise ValueError(f"非法尺寸/比例: {value}")
    return w, h


def derive_sizes(target: str, *, char_ratio: float = CHAR_RATIO,
                 bust_ratio: float = BUST_RATIO, max_side: int = 0) -> dict[str, Any]:
    """目标成片尺寸 → 各阶段尺寸（唯一入口）。

    - 融合图 / 场景图 = 目标尺寸向上取 16 倍数（只多裁不放大）；
    - 角色图长边 = char_ratio × 融合图长边（3:4）；
    - 胸像 = 说话视频，长边 = bust_ratio × 融合图长边（3:4，8 对齐，从融合图裁出）；
    - max_side > 0 时作为生图硬上限，只收缩不放大（收缩后成片会 upscale）。
    """
    tw, th = parse_size(target)
    fw, fh = _align_up(tw), _align_up(th)
    if max_side:
        cap = _align_down(max_side)
        if max(fw, fh) > cap:
            scale = cap / max(fw, fh)
            fw, fh = _align_down(fw * scale), _align_down(fh * scale)
    fusion_px = fw * fh
    char_h = _align_up(max(fw, fh) * char_ratio)
    char_w = _align_up(char_h * CHAR_ASPECT[0] / CHAR_ASPECT[1])
    bust_h = _align_up(max(fw, fh) * bust_ratio, CROP_ALIGN)
    bust_w = _align_up(bust_h * BUST_ASPECT[0] / BUST_ASPECT[1], CROP_ALIGN)
    return {
        "video": f"{tw}x{th}",
        "fusion": f"{fw}x{fh}",
        "scene": f"{fw}x{fh}",
        "character": f"{char_w}x{char_h}",
        "bust": f"{bust_w}x{bust_h}",
        "talking": f"{bust_w}x{bust_h}",
        "long_side": max(fw, fh),
        # 相对融合图的像素量，用来估本地生图耗时
        "cost": {"character": round(char_w * char_h / fusion_px, 2), "scene": 1.0, "fusion": 1.0},
    }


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
    # 尺寸唯一入口：VIDEO_TARGET → 其余阶段尺寸自动反推（*_SIZE 显式设置时优先）
    video_target: str = "360x640"
    char_ratio: float = CHAR_RATIO
    bust_ratio: float = BUST_RATIO
    image_max_side: int = 0             # >0 时作为生图硬上限（只收缩，不放大）
    char_size: str = "368x480"
    scene_size: str = "368x640"
    comp_size: str = "368x640"
    bust_size: str = "288x384"          # 胸像 / 说话视频尺寸
    size_plan: dict = field(default_factory=dict)

    # ---- 审核 ----
    # v5 默认关自动 VL 审核：qwen-vl 与生图抢本机内存，且质量由人工闸门兜底
    review_enabled: bool = False          # false 时跳过 VL 审核，候选图自动通过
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

    # ---- 动漫口型手工交接 ----
    # pipeline 只出任务包 + 收回调，不启 digital-human 的模型进程（互斥由人工把握）
    dh_base_url: str = "http://127.0.0.1:7860"
    pipeline_base_url: str = "http://127.0.0.1:8010"

    # ---- 原画布（editor，主应用）----
    # 每个故事一张 sv_graph；生成/选版在原画布独立窗口完成，pipeline 只回流采用图
    editor_base_url: str = "http://127.0.0.1:8010"

    # ---- 串行队列 ----
    queue_poll_interval: float = 1.5      # 无活可睡轮询秒数
    worker_groups: str = "text,image,audio,video"
    # 每组只起一个线程，跨进程不共享锁：多实例部署时改为 false 并单独跑 `python -m app.worker`
    worker_in_process: bool = True

    # ---- 阈值 ----
    pre_roll: float = 0.3
    post_roll: float = 0.3
    log_level: str = "INFO"

    # ---- 模型工作目录（ToolRunner 探活 / 自启用）----
    flux_home: str = str(Path.home() / "tools" / "Flux2Klein")
    qwen_image_home: str = str(Path.home() / "tools" / "qwen-image2.1")
    upscale_home: str = str(Path.home() / "tools" / "RealESRGAN-ncnn-vulkan")
    upscale_timeout: int = 300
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
    # 由 VIDEO_TARGET 反推；RENDER_WIDTH/RENDER_HEIGHT 仅作显式覆盖
    render_width: int = 360
    render_height: int = 640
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

    # 唯一尺寸旋钮：VIDEO_TARGET → 各阶段尺寸；显式 *_SIZE / RENDER_* 优先。
    video_target = _env("VIDEO_TARGET", Settings.video_target)
    char_ratio = _env_float("CHAR_RATIO", Settings.char_ratio)
    bust_ratio = _env_float("BUST_RATIO", Settings.bust_ratio)
    image_max_side = _env_int("IMAGE_MAX_SIDE", Settings.image_max_side)
    plan = derive_sizes(video_target, char_ratio=char_ratio,
                        bust_ratio=bust_ratio, max_side=image_max_side)
    vw, vh = parse_size(plan["video"])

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
        image_max_side=image_max_side,
        video_target=video_target,
        char_ratio=char_ratio,
        bust_ratio=bust_ratio,
        char_size=_env("CHAR_SIZE", plan["character"]),
        scene_size=_env("SCENE_SIZE", plan["scene"]),
        comp_size=_env("COMP_SIZE", plan["fusion"]),
        bust_size=_env("BUST_SIZE", plan["bust"]),
        size_plan=plan,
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
        upscale_home=_env("UPSCALE_HOME", Settings.upscale_home),
        upscale_timeout=_env_int("UPSCALE_TIMEOUT", Settings.upscale_timeout),
        render_width=_env_int("RENDER_WIDTH", vw),
        render_height=_env_int("RENDER_HEIGHT", vh),
        subtitle_enabled=_env_bool("SUBTITLE_ENABLED", Settings.subtitle_enabled),
        subtitle_font=_env("SUBTITLE_FONT", Settings.subtitle_font),
        subtitle_fontsize=_env_int("SUBTITLE_FONTSIZE", Settings.subtitle_fontsize),
        bgm_enabled=_env_bool("BGM_ENABLED", Settings.bgm_enabled),
        bgm_path=_env("BGM_PATH", Settings.bgm_path),
        log_level=_env("LOG_LEVEL", Settings.log_level),
        dh_base_url=_env("DH_BASE_URL", Settings.dh_base_url).rstrip("/"),
        pipeline_base_url=_env("PIPELINE_BASE_URL", Settings.pipeline_base_url).rstrip("/"),
        editor_base_url=_env("EDITOR_BASE_URL", Settings.editor_base_url).rstrip("/"),
        queue_poll_interval=_env_float("QUEUE_POLL_INTERVAL", Settings.queue_poll_interval),
        worker_groups=_env("WORKER_GROUPS", Settings.worker_groups),
        worker_in_process=_env_bool("PIPELINE_WORKER", Settings.worker_in_process),
    )
    settings.media_root.mkdir(parents=True, exist_ok=True)
    return settings


settings = load_settings()
