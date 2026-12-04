# Phase 0 环境与接口审计报告

> 审计时间：2026-12-04　分支：`story`　依据：`docs/design-v4-mvp-pipeline.md`、`docs/local-services.md`
> 性质：只读核查，未写业务代码、未改动已有模型环境。

## 1. 基础设施（实测连通）

| 组件 | 地址 | 实测状态 | 结论 |
| --- | --- | --- | --- |
| PostgreSQL `pgvector-server` | `127.0.0.1:5432` | ✅ 监听；库 `short-video` 可达，旧表 `sv_*`/`cut_*`/`items` 在位，**无 `pl_*` 表** | 新表建在 `short-video` 库，`pl_` 前缀隔离 |
| Temporal Server | `127.0.0.1:7233` | ✅ TCP 通；UI `8233` 监听 | 命名空间沿用 `default`，本流水线独立 TaskQueue |
| Redis | `127.0.0.1:6379` | ✅ 监听 | 本期编排走 Temporal，Redis 仅备用/缓存 |
| SeaweedFS | `8333 / 8888 / 9333` | ✅ 监听 | asset-store 底层 |
| asset-store (Go) | `http://127.0.0.1:8083` | ✅ `/healthz` 返回 `status=ok`（filer/master/s3 均 ok） | 复用上传 / 直链 |
| Elasticsearch | `9200` | ✅ 监听 | 本期不依赖 |
| FFmpeg / ffprobe | `/Users/liuquan/.local/bin/` | ✅ ffmpeg 9.0.2 | MediaAdapter 直接调二进制 |

- PG DSN（沿用现有工程约定）：`postgresql://postgres:123456@127.0.0.1:5432/short-video`
- 资源：内存 24 GiB（`hw.memsize=25769803776`），10 核。
- Python：系统 `python3.14.7`；现有工程 venv 与可用解释器为 **3.12**（`/Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12`、`~/.local/bin/python3.12`）。**新模块 venv 用 3.12**，避免 3.14 轮子缺失。

## 2. 凭证来源（不重复登记明文）

| 能力 | 来源 | 字段 / 实测 |
| --- | --- | --- |
| 方舟 LLM（Chat Completions，OpenAI 兼容） | `~/PycharmProjects/ai-writer/.env`（只读） | `DOUBAO_BASE_URL=https://ark.cn-beijing.volces.com/api/v3`；`DOUBAO_DEFAULT_MODEL=doubao-seed-2-0-mini-260428`；`DOUBAO_API_KEY` 存在。`ai-writer/app/config.py` 第 51–53 行读取这三项 |
| 火山 TTS | `~/PycharmProjects/video-cutter/.env` | 仅 `VOLC_API_KEY`（新版 X-Api-Key 单头）；资源 ID 默认 `seed-tts-2.0`；旧版 APP_ID/ACCESS_KEY 已停用 |
| 方舟 LLM 与火山 TTS | — | 两套独立凭证，不通用 |

## 3. 本机模型与接口契约

### 3.1 FLUX.2 klein 4B（生图主）
- 目录 `~/tools/Flux2Klein`；conda env `flux2`；HTTP `127.0.0.1:8000`；懒启动（核查时未起），`./run.sh` 启动、`./stop.sh` 停止。
- `GET /health` 探活；`POST /v1/images/generations`（JSON：`prompt/size/steps/seed`，**响应 PNG 二进制流**）；`POST /v1/images/edits`（multipart，`image` 字段可重复传多张参考图，PNG 流）。
- 尺寸：每边 256–2048，须为 16 的倍数；steps 默认 4；服务内全局串行排队。

### 3.2 qwen-image2.1（生图备，与 FLUX 同属 image 组互斥）
- 目录 `~/tools/qwen-image2.1`；conda env `qwen-image21`；代理 `127.0.0.1:50011`；`./start.sh` / `./stop.sh`。
- 端点 `/v1/images/generations`（文生，尊重 size）、`/v1/images/edits`（**单参考图**，忽略 size）、`/v1/images/img2img`（单参考图，尊重 size）；均返回 PNG 流；进程内单锁串行。

### 3.3 火山 TTS（经 video-cutter 代理，本期不直连）
- 可复用底层 `video-cutter/app/services/volc_tts.py`：`submit_task(text, speaker, params, resource_id, uid) -> (task_id, logid)`；`query_task(task_id) -> {status,audio_url,...}`（1 运行 / 2 成功 / 3 失败）；`download_audio(audio_url, dest_path)`。
- 现有路由（保持不动）：`GET /api/sound/volc/voices`、`POST /api/sound/volc/synthesize`（多音色批量异步 + DB worker）。
- **待 Phase 4 新增**：单音色阻塞式代理路由（submit→轮询→下载→返回音频/URL + 时长），内部复用 `volc_tts`，不重写火山对接。
- 音色清单：`video-cutter/app/data/volc_speakers.json`（`voice_type` 以 `_uranus_bigtts` 结尾，配 `seed-tts-2.0`）；可调 `speech_rate[-50,100]`、`loudness_rate[-50,100]`、`sample_rate`；情绪/音高本期不传。

### 3.4 MuseTalk-MLX（唇同步主，Phase 5）
- 代码来源：`~/PycharmProjects/digital-human/app/musetalk_runner.py`（常驻进程 stdin/stdout 逐行 JSON）、`musetalk_api.py`（`_Runner` 懒启动/串行/崩溃自愈）、`engines.py`（驱动选择）；**复制到本项目** `toolcli/lip/` 与 adapter，运行时不依赖 digital-human 路径。
- 权重 `~/tools/musetalk-mlx/weights-mlx`（config/unet/vae/whisper_encoder）；conda env `musetalk-mlx`，`import musetalk_mlx` 实测通过。
- 常驻协议：`{"cmd":"render","video":底片,"audio":wav,"out":mp4,"fps":0,"mlx_dir":...,"bbox":[x1,y1,x2,y2]}`；`{"cmd":"status"}`；`{"cmd":"exit"}`。
- 本期动作范围：只嘴动/眼神/轻微表情，**头部静止**；固定 bbox 裁切，避免 DWPose 每帧重检贴歪。

### 3.5 FasterLivePortrait（唇同步备，不驱动头部）
- 源码 `~/PycharmProjects/FasterLivePortrait-MLX/api.py`；conda env `fasterliveportrait-mlx`；HTTP `127.0.0.1:9871`，`POST /predict/`；本期仅口型后备。

### 3.6 rembg 抠图（已装，直接复用）
- venv `~/tools/rembg/.venv`：rembg 2.0.88 / onnxruntime 1.32.0，实测可导入。
- 模型 `~/tools/rembg/models/birefnet-general`、`birefnet-general-lite`；本期真人写实主用 general，lite 备选；isnet-anime 不接入。
- 人脸框：复用 digital-human `models/haarcascade_frontalface_default.xml` / `haarcascade_eye.xml`（Phase 5 复核精度）。

### 3.7 审核视觉模型（ReviewAdapter，可替换）
- 方案优先火山多模态 VL；本地备选 qwen-vl 代理 `127.0.0.1:50021`（后端 50020，conda `mlx-vlm`，OpenAI 兼容，自带串行锁）。VL 图片输入方式未核实前，ReviewAdapter 先落规则/占位实现。

### 3.8 其他
- FunASR `~/tools/funasr`，HTTP `50030`（可选对齐校验，本期可不接）。
- asset-store 契约：`POST /api/v1/files/upload`（multipart `file` + `prefix`）→ 返回 `url2`/`url`；直链 `/api/v1/files/access/{id}[.后缀]`；`POST /api/v1/files/delete?id=`；`GET /healthz`。
- 提示词英译：现有 `app/services/providers/text_ark.py`（`translate_with_fallback`，方舟 Prompt 模型）逻辑在新模块内重写一份，不跨包 import。

## 4. 进程分组与互斥（D9，24G）

| 分组 | 成员 | 规则 |
| --- | --- | --- |
| `image` | FLUX 8000、qwen-image 50011 | 同组串行；启动前先停 `heavy` |
| `heavy` | MuseTalk 常驻、FLP 9871 | 启动前先停 image 组（flux + qwenimage 都停）；唇同步单实例 |
| `light` | rembg(onnx)、ffmpeg、云端 HTTP（LLM / 火山 TTS 代理 / qwen-vl） | 不强占大模型内存，自身限流 |

具体内存槽位、关停等待时长在 Phase 1/5 接入时实测标定；互斥在 ToolRunner 层实现，对 Adapter 透明。

## 5. Temporal 范本（video-cutter/app/temporal/）

- `worker.py`：`Client.connect(TEMPORAL_ADDRESS, namespace=...)`；同步 Activity 用 `ThreadPoolExecutor` 包装；`Worker(task_queue, workflows, activities, activity_executor, max_concurrent_activities)`。
- `workflows.py`：`@workflow.defn` + `@workflow.run`；`workflow.execute_activity(name, args, start_to_close_timeout, retry_policy=RetryPolicy(maximum_attempts=...))`；`@workflow.signal` / `@workflow.query` 示例。
- `activities.py`：`@activity.defn(name=...)` 同步函数；Activity 无状态，入参出参只传 ID/路径/小对象。
- 范本配置：address `127.0.0.1:7233`、namespace `default`；本流水线 TaskQueue 另起 `pipeline-task-queue`。
- 依赖：video-cutter venv 已装 `temporalio 1.37.0`；新模块独立 venv 按同版本区间安装。

## 6. 缺口与待核实项（带入后续 Phase）

1. **PG**：`pl_*` 表尚未建；Phase 1 由 SQLAlchemy 建表，不依赖旧 `sv_*`。
2. **审核 VL**：火山 VL 是否支持图片输入、qwen-vl 图片入参格式，Phase 2 接入前核实；未核实前 ReviewAdapter 规则占位。
3. **video-cutter 阻塞式 TTS 代理**：现有只有异步批量路由；Phase 4 新增薄路由，复用 `volc_tts`。
4. **FLUX 多参考图上限**：文档记 ≤4 张；Phase 2/3 以 edits 接口实测为准，超限按「角色标准图 > 场景底图 > 历史构图」裁剪。
5. **MuseTalk 入参出参**：runner 协议已读；Phase 5 复制代码后用一条短音频端到端实测帧/时长/bbox。
6. **24G 并发槽位**：image/heavy 互斥切换的等待与内存峰值，Phase 2/5 实测标定。
7. **python 3.12 venv**：Phase 1 创建独立 venv，安装 fastapi/uvicorn/pydantic/sqlalchemy/psycopg/httpx/requests/temporalio/python-multipart。

## 7. 审计结论

基础设施（PG / Temporal / Redis / SeaweedFS / asset-store / ffmpeg）齐备可用；模型权重与 conda 环境就位；凭证来源明确；Temporal 与各 HTTP/子进程接口契约已摸清。**可进入 Phase 1：搭建 `pipeline/` 独立骨架 + SQLAlchemy `pl_*` 表 + Temporal 骨架 + LLM 适配器。**
