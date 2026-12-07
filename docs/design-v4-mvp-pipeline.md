# V4 短故事自动成片 MVP —— 完整可执行计划与设计文档

> 状态：
> **核心决策已确认（§3），待启动 Phase 0 环境审计**
> 。本文整合「本机已有工程事实」与外部架构分析，作为 Phase 0 之后全部开发的唯一依据。
> 关联文档：
> `docs/design.md`
> 、
> `docs/design-v2-image-video.md`
> （现有画布工程，本期不改）、
> `docs/design-v3-story-to-shot-video.md`
> （早期流水线设想，部分结论已被本文取代）。
> 本机事实核查时间：2026-12-03。



***

## 0. 两份方案的取舍结论

外部架构分析（ChatGPT 版）与本机早期 V3 设想存在分歧，本文按下表统一，**以「先跑通后端自动生产链路 + 中间资产审核闭环」为 MVP 目标**。



| 维度            | V3 早期设想                 | 外部分析                                     | 本文采纳结论                                                                                         |
| ------------- | ----------------------- | ---------------------------------------- | ---------------------------------------------------------------------------------------------- |
| 前端 / 画布       | 扩展现有 React Flow 节点图     | 不接画布，后端 API / CLI / 测试脚本验证               | **不接现有画布**。`editor/` 与节点图代码一律不动；另起一个**独立轻量开发页**用于查看角色 / 场景 / 融合图等资产并手动触发重生成（见 D13），不复用、不改造现有画布 |
| 编排            | 复用现有 Redis worker 队列    | Temporal Workflow/Activity               | **采用 Temporal**（服务已在 Docker 7233 运行）；现有 worker 队列不复用、不改动                                       |
| 配音            | 本地 CosyVoice            | 火山语音合成，本期不接 CosyVoice                    | **统一经 video-cutter 代理**转发火山 TTS；可改 video-cutter 但原接口不动；`SpeechService` 留接口，CosyVoice 后续可插拔（D2） |
| 审核闭环          | 未设计                     | 结构化审核 + 意见转修正 Prompt + 重生成 + 版本资产 + 重试上限 | **采纳，作为独立验收阶段**（§6）                                                                            |
| 代码位置          | 写在 `app/` 内 pipeline 子包 | 完全独立目录，不污染其他项目                           | **独立子包**`pipeline`\*\* + 共享工程根 `.venv` + `pl_` 表前缀 \*\*，不 import 现有画布代码（见 §11）                 |
| ORM           | 沿用现有 psycopg 裸 SQL      | SQLAlchemy                               | 新模块用 **SQLAlchemy**（独立 metadata）；不影响现有裸 SQL 代码                                                 |
| 媒体存储          | asset-store 8083        | 文件系统 + 资产表                               | 复用本机 **SeaweedFS / asset-store 8083**；资产元数据入库，大文件不入库、不进 Git                                    |
| 字幕 / 音效 / BGM | 未纳入                     | 最终渲染包含                                   | 纳入 Phase 7；字幕优先用已有台词文本烧录，ASR 仅作对齐校验                                                            |

### 0.1 本期明确不做



* 不接入现有 React Flow 画布、不做通用节点编排引擎；本期只做一个**独立轻量开发页**查看中间资产图并手动重生成 / 替换（D13），不做通用可视化工作台。

* 不做对话式修改、多 Agent 协作、动态重规划、复杂智能修复。

* 不重构、不修改 `ai-writer`、现有 `ai-short-video` 画布 / 队列代码；**不改动** `~/tools` 下已有模型权重与已有 conda 环境；如需新增模型 / 新环境，可在 `~/tools` 下另起目录与独立环境，不动已有项。

* 本期不接入 CosyVoice；不做用户自定义模型节点。

* 不做多角色同框口型交替调度（同框靠融合图静态呈现）。

* **本期只做真人写实风格**，不做动漫、卡通、3D、Q 版等非真人画风；动漫适配留待后续（MuseTalk 对真人脸效果最佳）。



***

## 1. 现状审计（实测事实，Phase 0 复核基线）

> 本机各服务端口 / 状态以 
>
> `docs/local-services.md`
>
>  为准；本节为设计时点快照，Phase 0 以该清单 + 实测复核。

### 1.1 运行中的服务（Docker / 本机）



| 组件               | 地址                           | 状态（核查时）                               | 用途                      |
| ---------------- | ---------------------------- | ------------------------------------- | ----------------------- |
| Temporal Server  | `127.0.0.1:7233`             | ✅ 运行中（`temporalio/auto-setup:1.26.2`） | 工作流编排                   |
| Temporal Web UI  | `127.0.0.1:8233`             | ✅ 运行中                                 | 查看 Workflow/Activity 历史 |
| Redis 7          | `127.0.0.1:6379`             | ✅ 运行中                                 | Temporal 后端 / 缓存        |
| SeaweedFS        | `8333 / 8888 / 9333`         | ✅ 运行中                                 | 大文件对象存储                 |
| asset-store（Go）  | `http://127.0.0.1:8083`      | ✅ 运行中；源码 `~/GoProjects/asset-store`   | 素材上传 / 访问（可复用）          |
| Elasticsearch    | `9200`                       | ✅ 运行中                                 | 本期可不依赖                  |
| FFmpeg / ffprobe | `/Users/liuquan/.local/bin/` | ✅ v9.0.2                              | 合成 / 运镜 / 拼接 / 字幕       |

### 1.2 本机模型与 conda 环境（`~/tools` / `~/PycharmProjects`）



| 能力                      | 目录 / 来源                                                                                | 运行环境                                                             | 调用方式                                   | 状态                                                                      |
| ----------------------- | -------------------------------------------------------------------------------------- | ---------------------------------------------------------------- | -------------------------------------- | ----------------------------------------------------------------------- |
| FLUX.2 klein 4B 生图 / 编辑 | `~/tools/Flux2Klein`                                                                   | conda `flux2`                                                    | HTTP，默认 `127.0.0.1:8000`，返回 PNG 流；按需自启 | ✅ 权重就位，核查时服务未启动（懒启动）                                                    |
| qwen-image 生图           | 本机 qwen 代理                                                                             | conda `qwen-image21`                                             | HTTP `127.0.0.1:50011`                 | ✅ 属「图像推理组」，与 flux、qwen-vl 同组互斥，彼此不同时启动                                  |
| qwen-vl 看图审核            | 本机 qwen-vl 代理                                                                          | conda `mlx-vlm`                                                  | HTTP `127.0.0.1:50021`（OpenAI 兼容）      | ✅ 属「图像推理组」，与生图进程互斥，不同时启动；VL 不可用时规则 / 占位兜底                               |
| 火山语音合成 TTS              | 经 **video-cutter 代理**转发；底层 `openspeech.bytedance.com`                                  | 云端，无本地模型                                                         | HTTP 调 video-cutter 新封装代理接口            | ✅ 凭证在 `video-cutter/.env`（`VOLC_API_KEY`，`seed-tts-2.0`）；本期不接 CosyVoice |
| MuseTalk-MLX 唇同步（主）     | 代码参考 `~/PycharmProjects/digital-human`，copy 进本项目；权重 `~/tools/musetalk-mlx/weights-mlx` | conda `musetalk-mlx`                                             | 常驻子进程，stdin/stdout 逐行 JSON；未自启则拉起，崩溃自愈 | ✅ 环境与权重就位；本期只做表情 / 眼神 / 嘴动，**头部静止**                                     |
| FasterLivePortrait（备）   | `~/PycharmProjects/FasterLivePortrait-MLX`（`api.py`）                                   | conda `fasterliveportrait-mlx`                                   | 本地 API / 子进程                           | ✅ 环境就位；本期仅作唇同步后备，不驱动头部运动                                                |
| FunASR（ASR，可选对齐校验）      | `~/tools/funasr`                                                                       | 独立 env                                                           | HTTP `50030`                           | ✅ 脚本就位，核查时未启动；本期可选                                                      |
| 抠图 rembg（BiRefNet）      | `~/tools/rembg`（模型 `models/birefnet-general`、`birefnet-general-lite`）                  | 独立 venv `~/tools/rembg/.venv`（rembg 2.0.88 / onnxruntime 1.32.0） | CLI `rembg i` 或 venv python 调 API      | ✅ **已安装**，无需再建 conda 环境，见 §10.4                                         |
| 人脸检测                    | rembg venv /digital-human 自带 Haar 级联（`models/haarcascade_*.xml`）                       | 随调用环境                                                            | OpenCV 检测人脸框                           | ⚠️ Phase 0 复核检测器精度                                                      |

### 1.3 数据库与依赖缺口（重要）



* **PostgreSQL 当前未运行**：容器 `pgvector-server` 处于 `Exited (255)`，`127.0.0.1:5432` 连接被拒。Phase 0 必须先启动 / 重建 PG，确认 `short-video` 库与 `sv_*` 旧表可达；新模块使用独立前缀 `pl_`，与旧表隔离。

* Python 侧：工程根 `.venv` 已装 fastapi /psycopg/pydantic/redis；`temporalio`、`SQLAlchemy`、`httpx` 补充装入同一根 `.venv`（全项目单一解释器），不另建模块 venv。

* **方舟 LLM 凭证来源**：从 `ai-writer`**&#x20;项目&#x20;**`.env` 读取 `DOUBAO_BASE_URL / DOUBAO_API_KEY / DOUBAO_DEFAULT_MODEL`（OpenAI 兼容 Chat Completions，当前默认模型 `doubao-seed-2-0-mini-260428`）；新模块不另存一份明文 Key，路径可配置。

* **火山 TTS 凭证来源**：在 `video-cutter/.env`（`VOLC_API_KEY` 单头鉴权，资源 ID `seed-tts-2.0`）。新流水线不直连火山 TTS，统一经 video-cutter 代理调用。

* 两套火山能力（方舟 LLM / 语音合成）相互独立，凭证不通用。

### 1.4 现有工程可借鉴、但不复用的资产



* 提示词英译：`app/services/providers/text_ark.py`（中文 → 英文 flux 提示词）逻辑可在新模块重写一份，不跨包 import。

* ffmpeg 运镜 / 形变 / 拼接：`app/services/providers/video_ffmpeg.py` 的滤镜思路可参考；新模块在自己的 media adapter 内实现。

* 脏节点指纹、SSE、队列等画布机制本期不使用。



***

## 2. 产品目标与生产流程

### 2.1 目标

输入一段笑话 / 短故事，后端自动产出一条带角色对话、人物场景融合、人物开口说话、含字幕的短视频；中间图片资产经过**自动审核闭环**，通过才入库进入下一阶段。

### 2.2 端到端流程



```
A 用户输入故事
 → B 故事扩写（火山 LLM，剧本 JSON）
 → C 剧本拆分镜 + 角色提取 + 场景提取（火山 LLM，结构化 JSON）
 → D 角色标准图生成（FLUX）──▶ D' 角色图审核 ──不通过→按意见重生成（新版本）
 → E 无人物场景背景图（FLUX）──▶ E' 场景图审核 ──不通过→重生成
 → F 火山语音合成（按角色音色）
 → G 音频时长分析（ffprobe 实测）→ 回填镜头时长/运镜/是否多图
 → H 人物+场景融合图（FLUX 多参考图）──▶ H' 融合图审核 ──不通过→重生成
 → I 人物抠图（RGBA + Mask + 人脸框）──▶ I' 抠图质量审核（可选）
 → J 口型驱动（MuseTalk-MLX 主 / FasterLivePortrait 备）→ 说话人头视频
 → K 人物视频回贴场景背景（ffmpeg overlay）
 → L 镜头运镜 / 镜头视频化
 → M 字幕 + 音效/BGM（可选）+ 音画同步
 → N 多镜头拼接 → 导出 MP4 成片
```

### 2.3 镜头类型与标记



| shot\_type | 含义   | 是否需要唇同步              |
| ---------- | ---- | -------------------- |
| SPEAKING   | 说话镜头 | `needs_lipsync=true` |
| ACTION     | 动作镜头 | 否（可用运镜 / 静态融合图）      |
| REACTION   | 反应镜头 | 否（必要时轻口型，本期按否处理）     |



***

## 3. 已确认决策点（用户 2026-12-03 拍板）



| 编号  | 决策点       | 结论                                                                                                                                                                                                                       |
| --- | --------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| D1  | 新模块代码位置   | 放在 `~/PycharmProjects/ai-short-video/pipeline/` 独立子包，独立 `pl_` 表前缀，不 import 现有 `app/`；Python 解释器与全项目共享根 `.venv`                                                                                                           |
| D2  | 配音链路      | **统一走 video-cutter 项目代理**转发火山语音合成；可修改 video-cutter，但**原有接口尽量不动**，在其上封装新的代理接口；本期不接 CosyVoice                                                                                                                              |
| D3  | 编排引擎      | **从 Phase 1 起即采用 Temporal**（服务已运行），Python SDK `temporalio` 装入工程根 `.venv`；不自研 Redis 队列 / 状态机兜底。范本参照 `video-cutter/app/temporal/`                                                                                          |
| D4  | 数据库       | 启动现有 `pgvector-server` 容器，新建 `pl_*` 表；不依赖旧 `sv_*` 表                                                                                                                                                                      |
| D5  | 审核模型      | 优先火山多模态 VL 做图审；封装 `ReviewAdapter`，接口可换；VL 不可用时先规则 / 占位                                                                                                                                                                   |
| D6  | 素材存储      | 复用 asset-store 8083 / SeaweedFS；本地 `media/` 目录作中转                                                                                                                                                                        |
| D7  | 方舟 LLM 凭证 | **从&#x20;**`ai-writer`**&#x20;项目读取** `.env` 中的 `DOUBAO_*`，不重复登记明文 Key                                                                                                                                                    |
| D8  | 唇同步实现     | 参考 `digital-human` 项目，相关代码 copy 到本项目；**本期只做表情、眼神、嘴动，头部不动**；子进程调用，未启动则自启                                                                                                                                                  |
| D9  | 进程互斥      | ToolRunner 统一管理自启动与互斥：生成图前停掉其他重模型进程；跑其他模型前停掉生成图进程（flux + qwenimage），详见 §9.4                                                                                                                                              |
| D10 | 抠图环境      | rembg **已安装**于 `~/tools/rembg/.venv`，直接复用，不再新建环境                                                                                                                                                                         |
| D11 | 画面风格      | 第一期**真人写实**；角色图 / 场景图 / 融合图与唇同步均按真人脸处理，不生成动漫 / 卡通 / 3D/Q 版形象                                                                                                                                                             |
| D12 | Git 分支    | 本期改造的**全部代码、配置、脚本、依赖、迁移与文档改动**都在 `story` 分支开发，**暂不合并回&#x20;**`main`；`main` 保持基线不动，本期不发起合并到 `main` 的 PR/merge                                                                                                             |
| D13 | 开发可视化页    | 提供一个**独立开发页面模块**（不接现有 React Flow 画布）：按任务 / 角色 / 场景 / 镜头查看角色标准图、场景背景图、融合图、抠图 / 口型结果等资产与审核状态；支持对单张图 / 单个场景**手动触发重生成**。MVP 阶段重生成后**直接替换**当前资产指向（新版本入库，`current_asset_id` 指向新图），旧版本与审核记录仍留档；页面为轻量静态页 + 后端只读 / 重生成接口，不做可视化编辑器 |
| D14 | 模型扩展目录    | 已有模型权重与 conda 环境保持不动；后续如需新增生图 / 唇同步 / 审核等模型，可在 `~/tools` 下新建目录与独立环境，经 Adapter + ToolRunner 接入，不污染已有环境                                                                                                                    |

> 后续任一决策调整，只影响对应 adapter / 配置，不动业务流程骨架。



***

## 4. 总体架构

### 4.1 分层



```
┌─────────────────────────────────────────────────────────────┐
│ 入口层  FastAPI 路由（提交故事 / 查询状态 / 审核记录 / 取成片 /   │
│         资产查看 / 手动重生成）+ 独立开发静态页（D13）           │
│         CLI 脚本 / pytest 用例                                 │
├─────────────────────────────────────────────────────────────┤
│ 编排层  Temporal Workflow：ProductionWorkflow + 子流程         │
│         Activity：各阶段一步一个 Activity，带超时/重试/补偿      │
├─────────────────────────────────────────────────────────────┤
│ 业务层  pipeline/ 领域服务：剧本、角色、场景、分镜、资产、审核   │
│         状态机、时长决策、版本管理、审核意见→修正 Prompt        │
├─────────────────────────────────────────────────────────────┤
│ 适配层  Adapter 接口：LLM / TTS / Image(FLUX) / Review /       │
│         Matting / LipSync / Media(ffmpeg) / ASR               │
├─────────────────────────────────────────────────────────────┤
│ 工具层  ToolRunner：统一子进程/HTTP 调用，环境、目录、超时、      │
│         取消、日志、错误分类；禁止业务代码散落 subprocess        │
├─────────────────────────────────────────────────────────────┤
│ 存储层  PostgreSQL(pl_*) 元数据 · SeaweedFS/asset-store 媒体 ·  │
│         本地 media/ 中转 · Temporal 执行历史（不存大文件）       │
└─────────────────────────────────────────────────────────────┘
```

### 4.2 职责划分（Temporal vs 业务库 vs 文件系统）



* **Temporal**：Workflow/Activity 执行历史、重试、超时、长任务恢复、分镜并行、取消、审核循环控制。**不在 Workflow State 里放媒体文件路径以外的大对象**。

* **业务 PostgreSQL**：故事、剧本、角色、场景、分镜、资产元数据、版本、审核记录、生产任务业务状态。

* **文件系统 / 对象存储**：图片、音频、视频、Mask、中间产物；库内只存 URL / 相对路径。

### 4.2.1 Temporal 开发约束（必须遵守）



* **Workflow 保持确定性**：workflow 代码里不直接调外部接口、不读当前时间、不随机、不跑阻塞 IO；所有 LLM / 生图 / TTS / 抠图 / 唇同步 /ffmpeg 调用一律封装成 **Activity**，workflow 只负责编排、分支、并行与审核循环。

* **Activity 无状态**：输入输出走可序列化的小对象（ID、路径、参数）；大媒体文件不进 activity 入参出参，只传路径 / URL。

* **双进程**：FastAPI 入口进程 + 独立 Temporal Worker 进程；Worker 注册本流水线的 workflow 与 activity，连本机 7233。

* **状态双写**：执行历史归 Temporal；故事 / 角色 / 场景 / 分镜 / 资产 / 审核等业务状态仍落 PostgreSQL，供查询与恢复。

* **重试 / 超时**：每个 activity 显式配置 `start_to_close_timeout` 与 `RetryPolicy`；长任务（生图、唇同步、渲染）给长超时与有限重试。

* **范本**：照搬 `video-cutter/app/temporal/` 的 `workflows.py / activities.py / worker.py` 结构；同步 activity 用线程池执行器包装。

### 4.3 工作流结构



```
ProductionWorkflow
├── ScriptWorkflow
│   ├── ExpandStory
│   ├── SplitScript
│   └── ExtractCharactersAndScenes
├── CharacterAssetWorkflow（每角色并行）
│   └── GenerateAndReviewCharacterImage
├── SceneAssetWorkflow（每场景并行）
│   └── GenerateAndReviewSceneImage
├── AudioWorkflow（每镜头台词并行）
│   ├── GenerateSpeech
│   └── AnalyzeAudioDuration
├── ShotWorkflow（每镜头并行）
│   ├── GenerateAndReviewComposition
│   ├── RemoveBackground
│   ├── GenerateLipSync        （needs_lipsync 时）
│   └── ComposeScene
└── FinalRenderWorkflow
    ├── RenderShots
    ├── AddSubtitle
    ├── MergeShots
    └── ExportVideo
```

`GenerateAndReviewCharacterImage / SceneImage / Composition` 内部都是「生成 → 审核 → 不通过则出修正 Prompt → 新版本重生成」的循环，受最大重试次数约束。



***

## 5. 数据模型（PostgreSQL，前缀 `pl_`）

> 元数据入库；媒体文件只存
> `file_path / url`
> 。所有表含
> `created_at / updated_at`
> 。

### 5.1 `pl_story` 故事主表



| 字段                | 类型           | 说明                                                                                                                                                  |
| ----------------- | ------------ | --------------------------------------------------------------------------------------------------------------------------------------------------- |
| id                | BIGSERIAL PK |                                                                                                                                                     |
| title             | TEXT         |                                                                                                                                                     |
| raw\_text         | TEXT         | 用户原始故事                                                                                                                                              |
| status            | TEXT         | `DRAFT / PRODUCING / SCRIPT_READY / ASSETS_READY / COMPOSITION_READY / AUDIO_READY / LIPSYNC_READY / REVIEW_FAILED / COMPLETED / FAILED / CANCELED` |
| config            | JSONB        | 画幅、分辨率、画风、重试上限、停顿阈值等                                                                                                                                |
| workflow\_id      | TEXT         | Temporal 执行 ID                                                                                                                                      |
| final\_video\_url | TEXT         | 成片地址                                                                                                                                                |
| error             | TEXT         | 最新错误                                                                                                                                                |

### 5.2 `pl_script` 剧本



| 字段                | 说明                  |
| ----------------- | ------------------- |
| id / story\_id FK |                     |
| content           | 剧本正文                |
| outline           | JSONB：标题、题材、全局画风、画幅 |
| model / params    | LLM 模型名与参数          |

### 5.3 `pl_character` 角色



| 字段                                                                  | 说明                                        |
| ------------------------------------------------------------------- | ----------------------------------------- |
| id / story\_id                                                      |                                           |
| char\_id                                                            | 业务稳定 ID（`c1`…），全流程复用                      |
| name / age / appearance / face / hairstyle / outfit / body / traits | 外貌设定                                      |
| personality / speaking\_style                                       | 性格、说话风格                                   |
| voice                                                               | JSONB：gender /pitch/speed/voice\_id/ 参考音频 |
| portrait\_prompt                                                    | 标准图 Prompt（中 / 英）                         |
| status                                                              | `PENDING / READY / REVIEW_FAILED`         |
| current\_asset\_id                                                  | 当前通过审核的标准图资产 ID                           |

### 5.4 `pl_scene` 场景



| 字段                                                             | 说明                      |
| -------------------------------------------------------------- | ----------------------- |
| id / story\_id                                                 |                         |
| scene\_id                                                      | 业务稳定 ID（`s1`…），同场景多镜头复用 |
| name / structure / objects / lighting / color / activity\_area | 场景设定                    |
| background\_prompt                                             | 背景图 Prompt              |
| status / current\_asset\_id                                    | 同上                      |

### 5.5 `pl_shot` 分镜



| 字段                                                          | 说明                                         |
| ----------------------------------------------------------- | ------------------------------------------ |
| id / story\_id                                              |                                            |
| shot\_id / sequence                                         | 业务 ID、顺序                                   |
| shot\_type                                                  | `SPEAKING / ACTION / REACTION`             |
| scene\_id                                                   | 关联场景                                       |
| characters\[]                                               | 出场角色 char\_id                              |
| speaker\_id                                                 | 说话角色（可空）                                   |
| dialogue / action / expression / emotion                    | 台词、动作、表情、情绪                                |
| visual\_description / background\_description / composition | 画面 / 背景 / 构图                               |
| estimated\_duration                                         | LLM 预估时长（仅参考）                              |
| audio\_url / audio\_duration\_sec                           | 实测音频与时长                                    |
| duration\_sec                                               | 最终镜头时长（实测音频 + 前后置停顿）                       |
| camera\_motion / need\_multi\_image                         | 运镜、是否多图拼接                                  |
| needs\_lipsync                                              | 是否口型驱动                                     |
| status                                                      | `PENDING / READY / REVIEW_FAILED / FAILED` |
| current\_asset\_id                                          | 最终镜头成片资产 ID                                |

### 5.6 `pl_asset` 资产版本表（每次生成新版本，不覆盖旧版）



| 字段                          | 说明                                                                         |
| --------------------------- | -------------------------------------------------------------------------- |
| id / story\_id              |                                                                            |
| asset\_type                 | `CHARACTER / SCENE / COMPOSITION / MATTE / TALKING / CLIP / AUDIO / FINAL` |
| ref\_type / ref\_id         | 归属：character /scene/shot 及其业务 ID                                           |
| version                     | 同 ref 下递增版本号                                                               |
| file\_path / url            | 媒体位置                                                                       |
| prompt / repair\_prompt     | 原始 Prompt / 审核后修正 Prompt                                                   |
| model\_name / model\_params | 模型与参数快照                                                                    |
| source\_asset\_ids          | 参考图 / 上游资产 ID 列表（JSONB）                                                    |
| review\_status              | `CANDIDATE / REVIEWING / APPROVED / REVIEW_FAILED / REJECTED`              |
| created\_at                 |                                                                            |

### 5.7 `pl_review` 审核记录表



| 字段                       | 说明                            |
| ------------------------ | ----------------------------- |
| id / asset\_id / version | 关联资产与版本                       |
| passed                   | BOOLEAN                       |
| score                    | 0–100                         |
| issues                   | JSONB：`[{type, description}]` |
| repair\_suggestion       | JSONB：修正建议列表                  |
| reviewer\_model          | 审核模型 / 规则版本                   |
| raw\_response            | 审核原始返回（留档）                    |
| created\_at              |                               |

### 5.8 资产目录（对象存储 / 本地中转）



```
media/<story_id>/
  characters/<char_id>/v<N>/portrait.png
  scenes/<scene_id>/v<N>/background.png
  shots/<shot_id>/v<N>/composition.png
  shots/<shot_id>/v<N>/matte.png  mask.png  face.json
  shots/<shot_id>/v<N>/talk.mp4
  shots/<shot_id>/v<N>/clip.mp4
  audio/<shot_id>.wav
  final.mp4
```

> 旧版本一律保留，不删除、不覆盖；
> `.gitignore`
> 排除整个
> `media/`
> 与模型权重。



***

## 6. 中间资产审核闭环（MVP 核心）

### 6.1 适用资产



| 资产类型         | 审核重点                            |
| ------------ | ------------------------------- |
| 角色标准图        | 外貌、五官、发型、服装、角色身份一致性、画风统一        |
| 场景背景图        | 空间结构、环境物件、光照、构图、留白活动区、无人物       |
| 人物融合图        | 人物身份 / 服装、位置、比例、光照匹配、透视、阴影、遮挡   |
| 人物抠图         | 边缘质量、头发 / 半透明处理、人物完整度、Mask、背景残留 |
| 最终合成镜头（可选抽审） | 人物与背景融合、画面完整、口型对齐、无悬浮 / 穿帮      |

### 6.2 统一状态机



```
生成新版本 ──▶ CANDIDATE ──▶ REVIEWING
                                  ├─ passed=true ──▶ APPROVED（成为正式资产，进下一阶段）
                                  └─ passed=false ──▶ 记录 issues + repair_suggestion
                                                          │
                                              未超最大次数 ──▶ 生成修正 Prompt ──▶ 新版本（回到 CANDIDATE）
                                              已达最大次数 ──▶ REVIEW_FAILED（任务暂停在该阶段，留全部记录）
```

### 6.3 结构化审核结果（不能只回一段自然语言）



```
{
  "asset_id": "asset_001",
  "version": 2,
  "passed": false,
  "score": 65,
  "issues": [
    { "type": "CHARACTER_INCONSISTENCY", "description": "发型与标准角色图不一致" },
    { "type": "COMPOSITION_ERROR", "description": "人物位置偏离预期" }
  ],
  "repair_suggestion": [
    "保持角色原有发型和面部特征",
    "将人物移动到画面左侧"
  ]
}
```

问题类型枚举：`CHARACTER_INCONSISTENCY / COMPOSITION_ERROR / LIGHTING_MISMATCH / PERSPECTIVE_ERROR / PROPORTION_ERROR / SHADOW_ERROR / MASK_EDGE_QUALITY / BACKGROUND_RESIDUE / BLUR_LOW_QUALITY / OTHER`。

### 6.4 重试与失败处理



* 最大审核重生成次数默认 **3 次**，可在 `config` 配置；达到上限：资产置 `REVIEW_FAILED`，生产任务暂停在当前阶段，保留全部版本图、审核记录、修正 Prompt，返回明确错误；**禁止无限循环**。

* 审核可跳过：`REVIEW_ENABLED=false` 时不调 VL，候选图自动通过（`reviewer_model=skipped`，审核记录仍留档），便于本地快速出图联调；默认开启 VL 审核。

* 审核 Adapter 抽象：`ReviewAdapter.review(asset_type, image_path, context) -> ReviewResult`。优先火山多模态 VL；若图片输入方式不被支持，先落规则 / 占位实现，后续替换模型不改业务流程。

* 审核不通过时：旧图保留、审核结果留档、修正 Prompt 入新版本 `repair_prompt`；不覆盖历史版本。

### 6.5 审核意见 → 修正 Prompt 规则



1. 把 `issues.description` 逐条转成画面约束；`repair_suggestion` 并入生成 Prompt。

2. 保留原始 Prompt 中正确的部分（角色身份、场景、画风），只针对问题项修订。

3. 一致性类问题强制带回角色标准图 / 场景底图作为参考图。

4. 修正 Prompt 经英译后再喂 FLUX（§9.5）。

### 6.6 开发可视化页与手动重生成（D13）



* **定位**：一个独立的轻量开发页面，由 `pipeline` 的 FastAPI 直接托管静态文件（路由如 `/dev`），**不接现有&#x20;**`editor/`**&#x20;与 React Flow 画布**；仅本机开发用，不做登录鉴权，不做可视化编辑器 / 局部重绘 / 参数面板。

* **页面内容**：


  * 任务列表：故事标题、当前阶段、整体状态。

  * 选中任务后分栏展示：**角色**（标准图、版本号、审核状态、审核意见、原始 / 修正 Prompt）、**场景**（背景图、状态）、**镜头**（融合图、抠图结果、口型视频缩略、配音时长）。

  * 每张资产图支持放大查看；历史版本可列表查看（只读）。

* **只读接口**（`api/`）：


  * `GET /api/pipeline/tasks`：任务列表与状态。

  * `GET /api/pipeline/tasks/{id}/characters`、`/scenes`、`/shots`：返回各资产图片 URL、当前版本、`review_status`、`issues`、`prompt / repair_prompt`。

  * 图片经资产存储 / 本地 `media/` 出可访问 URL，不把大文件塞进接口 JSON。

* **手动重生成接口**：`POST /api/pipeline/assets/{asset_id}/regenerate`（或按 `char_id / scene_id / shot_id + asset_type` 定位），可带可选备注并入修正 Prompt。


  * **MVP 直接替换**：复用对应生成 Activity（角色标准图 / 场景背景图 / 融合图）走一遍「生成 → 审核」闭环；新版本入库后，把对应 `current_asset_id` 指向新图；**旧版本图与审核记录仍保留留档**，不物理删除。

  * 重生成仍受 §6.4 最大重试次数与互斥约束；页面按钮置进行态，前端轮询状态刷新结果。

* **边界**：页面只做「看 + 触发重生成 / 替换」，不做台词改写、不做画面拖拽编辑、不做多版本对比择优落库（本期默认通过审核即替换当前版本）。



***

## 7. 各阶段详细设计

### 7.1 故事扩写 `ExpandStory`



* **输入**：`raw_text`、题材、目标篇幅、全局画风偏好。

* **处理**：方舟 Chat Completions（OpenAI 兼容，凭证读 `ai-writer/.env` 的 `DOUBAO_*`）；保留原笑点 / 反转，补全对白、语气、情绪、动作；控制角色数与场景数；输出结构化 JSON（标题、题材、全局画风、剧本正文）。

* **输出**：`pl_script`。

* **失败**：LLM 超时 / 解析失败重试 2 次；仍失败则把原文作为剧本正文透传，标记 `degraded=true`。

### 7.2 拆分镜 + 角色 + 场景 `SplitScript / Extract`



* **输入**：剧本。

* **处理**：LLM 强制 JSON，产出 `characters[]`、`scenes[]`、`shots[]`；后端 pydantic 校验，缺字段回退重修一次。

* **镜头字段**见 §5.5；镜头类型与 `needs_lipsync` 由 LLM 初判，后端按台词非空校正。

* **复用键**：角色按 `char_id` 归并，场景按 `scene_id` 归并；同场景多镜头复用同一背景资产。

### 7.3 角色标准图 `GenerateAndReviewCharacterImage`



* **输入**：角色卡 + 全局画风（本期固定真人写实）。

* **处理**：FLUX 文生图，**真人写实照片质感**正面半身参考立绘，纯色 / 简单背景，不画场景；不生成动漫 / 卡通 / 3D/Q 版形象；进入 §6 审核闭环。

* **输出**：通过审核的 `CHARACTER` 资产，回写 `character.current_asset_id`。

### 7.4 场景背景图 `GenerateAndReviewSceneImage`



* **输入**：场景设定 + 全局画风（本期真人写实影视 / 生活质感）。

* **处理**：FLUX 文生图，明确无人空镜，预留人物活动区，写实光照；进入审核闭环。

* **输出**：`SCENE` 资产，回写 `scene.current_asset_id`。

### 7.5 语音合成 `GenerateSpeech`



* **链路**：新流水线 **不直连火山 TTS**，统一经 `video-cutter` 项目代理转发。


  * 现有可复用底层：`video-cutter/app/services/volc_tts.py`（`submit_task / query_task / download_audio`，异步 submit→poll→下载）、`app/data/volc_speakers.json`（音色清单，`seed-tts-2.0`）。

  * **原有接口尽量不动**：保留现有 `POST /api/sound/volc/synthesize`（多音色批量异步）、`GET /api/sound/volc/voices` 等。

  * **新增封装代理接口**（在 video-cutter 内加薄路由）：单音色、阻塞式「提交→轮询→下载→返回音频文件 / URL + 时长」，供本流水线直接调用；内部复用 `volc_tts` 服务，不重写火山对接逻辑。

* **接口**：



```
class SpeechService(Protocol):
    async def generate(self, text: str, voice_id: str, output_path: str, **kwargs) -> SpeechResult: ...
```

本项目 `TtsAdapter` 通过 HTTP 调 video-cutter 新代理接口；`voice_id` 映射到火山 `voice_type`。



* **处理**：角色 ↔ 音色映射；保存原文、音色信息、音频、参数；实测时长。

* **能力边界**：语速 `speech_rate`、音量 `loudness_rate`、采样率等仅在火山 TTS 实际支持时传入（现有批量接口支持 `speech_rate/loudness_rate/sample_rate`，情绪 / 音高本期不传）；**不支持的能力不伪造**。

* **降级**：合成失败可用默认音色兜底并标记 `voice_fallback=true`；仍失败则镜头置 `FAILED`，不中断其他镜头。

### 7.6 音频时长分析 `AnalyzeAudioDuration`



* **实测**：ffprobe 取音频真实时长，**不以 LLM 预估为准**。

* **镜头时长公式**：`duration_sec = audio_duration_sec + pre_roll + post_roll`（前后置停顿默认 0.3s，可配）。

* **时长 → 运镜 / 拼接决策**：



| 条件            | 时长            | 运镜                       | 拼接           |
| ------------- | ------------- | ------------------------ | ------------ |
| 无台词           | 1.5–2.5s      | zoom\_out / pan / static | 单图运镜         |
| 台词 ≤ 3s       | 音频 + 0.3s 尾留白 | 轻推 /static               | 单图           |
| 台词 3–8s       | 音频时长          | 缓推 / 横移                  | 单图 + 运镜      |
| 台词 > 8s 或动作明显 | 切 2 段         | 段间 crossfade             | 同场景 2 张变体图拼接 |

### 7.7 人物场景融合 `GenerateAndReviewComposition`



* **输入**：场景底图、角色标准图、姿态 / 构图要求、镜头画面描述。

* **处理**：FLUX 图生图（多参考图，≤4 张，见 §9.3），保持**真人写实**质感；保持角色身份与服装，比例 / 位置 / 光照 / 透视 / 阴影 / 遮挡合理；进入审核闭环。

* **输出**：`COMPOSITION` 资产。

### 7.8 人物抠图 `RemoveBackground`



* **输入**：融合图。

* **实现**：复用已安装的 rembg（`~/tools/rembg/.venv`，本期真人写实主用 `birefnet-general`，`birefnet-general-lite` 作轻量备选；isnet-anime 等动漫模型本期不接入）；输出人物 RGBA 图、Mask、人脸框 `bbox`、必要关键点；处理边缘、头发、半透明、背景残留；可选走抠图质量审核。

* **失败降级**：抠图失败则整图进唇同步（不裁人头）并告警。

### 7.9 口型驱动 `GenerateLipSync`



* **统一接口**：



```
class LipSyncService(Protocol):
    async def sync(self, face_image_path: str, audio_path: str, bbox: dict, out_path: str) -> LipSyncResult: ...
```



* **实现来源**：参考 `~/PycharmProjects/digital-human`，把 `musetalk_runner.py`（常驻子进程，stdin/stdout 逐行 JSON）、`musetalk_api.py` 的进程托管 / 自愈逻辑、`engines.py` 中相关调用段 **copy 到本项目** `toolcli/lip/` 与 adapter；不跨项目 import。

* **本期动作范围（D8）**：只做**嘴部口型 + 眼神 / 眨眼等轻微表情**，**头部保持静止**，不做头部姿态摆动、不做 FLP 头部驱动；眼神 / 眨眼沿用 digital-human 的 calm 驱动（稳定正视、轻微眨眼），不使用乱转眼球的驱动。

* **运行方式**：conda `musetalk-mlx` 解释器拉起常驻渲染进程；进程未启动则 ToolRunner 自启，崩溃下次调用自愈；权重目录 `~/tools/musetalk-mlx/weights-mlx`。任务协议：`{"cmd":"render","video":底片,"audio":配音wav,"out":输出mp4,"fps":0,"mlx_dir":权重目录,"bbox":[x1,y1,x2,y2]}`。

* **适配**：MuseTalk-MLX（主）、FasterLivePortrait（备，仅口型后备，不驱动头部）；节点参数可强制指定。

* **输入**：人物 / 人头图层、真实语音、人脸区域；**输出**：与音频时长对齐的说话人头视频（保留 alpha 或纯色幕供键控）。

* **降级**：主引擎失败切备引擎；都失败则退化为「融合底图 + 运镜 + 音频」的静态说话镜头。

### 7.10 背景合成 `ComposeScene`



* **输入**：融合底图、说话人头视频（含 alpha / 幕布）、音频、人脸框、时长、运镜。

* **处理**（ffmpeg）：底图标准化 → 运镜滤镜 → 人头视频去背（alpha 直通或 `colorkey` 键控）→ 按 bbox 对齐回原人脸位置 `overlay` → 混入台词音频 → 时长对齐。

* **多图拼接**：需两张变体时，两段片段 `xfade` 拼接。

* **输出**：`CLIP` 单镜头成片。

### 7.11 最终渲染 `RenderShots / AddSubtitle / MergeShots / ExportVideo`



* 运镜 / 镜头视频化、多镜头 concat 统一尺寸帧率；字幕优先用已有台词文本烧录（ASR 仅校验对齐）；可选音效 / BGM；音画同步；导出 H.264 MP4。



***

## 8. 适配层与 ToolRunner 规范

### 8.1 Adapter 清单



| Adapter          | 职责                                                        | 本期实现                                     |
| ---------------- | --------------------------------------------------------- | ---------------------------------------- |
| `LlmAdapter`     | 方舟 Chat Completions（扩写 / 拆分镜 / 审核意见）；凭证读 `ai-writer/.env` | HTTP（OpenAI 兼容）                          |
| `TtsAdapter`     | 火山语音合成，经 **video-cutter 代理**新封装接口                         | HTTP 调 video-cutter                      |
| `ImageAdapter`   | FLUX 文生图 / 图生图；含 qwen-image 生图                            | HTTP 8000 / 50011，懒启动，image 组互斥（Phase 2） |
| `ReviewAdapter`  | 图片结构化审核；`REVIEW_ENABLED=false` 可跳过自动通过                    | 本地 qwen-vl 50021 / 规则占位，可替换（Phase 2）     |
| `MattingAdapter` | rembg 分割 + Mask + 人脸检测                                    | 子进程，`~/tools/rembg/.venv`                |
| `LipSyncAdapter` | 唇同步（MuseTalk 主 / FLP 备），头不动                               | 常驻子进程，conda `musetalk-mlx`               |
| `MediaAdapter`   | ffmpeg 合成 / 运镜 / 拼接 / 字幕 / 探测                             | 子进程                                      |
| `AsrAdapter`     | 音频对齐校验（可选）                                                | funasr 50030                             |

### 8.2 ToolRunner 统一执行契约

业务代码**禁止散落&#x20;**`subprocess`，一律经 `ToolRunner.run(...)`：



* 指定工具、真实运行环境（conda env / 解释器）、工作目录、环境变量、超时。

* 捕获 stdout /stderr；stdout 仅结果 JSON，日志走 stderr。

* 支持进程树取消；记录执行日志与耗时。

* 统一错误分类：`ToolNotFound / Timeout / ModelError / InvalidOutput / Cancelled / ConfigError`。

* 支持 `health` 探活；服务类工具先探活再调用，未就绪按现有懒启动模式拉起。

### 8.3 本地工具环境映射



| 工具                 | 工作目录                                                              | 运行环境                           | 调用                        |
| ------------------ | ----------------------------------------------------------------- | ------------------------------ | ------------------------- |
| FLUX               | `~/tools/Flux2Klein`                                              | conda `flux2`                  | HTTP 8000                 |
| qwen-image         | 本机 qwen 代理                                                        | conda `qwen-image21`           | HTTP 50011（属生成图组）         |
| 火山 TTS             | 经 `video-cutter` 代理                                               | 云端                             | HTTP 调 video-cutter 新代理接口 |
| 抠图 rembg           | `~/tools/rembg`                                                   | venv `~/tools/rembg/.venv`     | `rembg i` / venv python   |
| MuseTalk-MLX       | 代码 copy 至本项目 `toolcli/lip/`；权重 `~/tools/musetalk-mlx/weights-mlx` | conda `musetalk-mlx`           | 常驻子进程 stdin/stdout JSON   |
| FasterLivePortrait | `~/PycharmProjects/FasterLivePortrait-MLX`                        | conda `fasterliveportrait-mlx` | 子进程 / 本地 API              |
| FunASR（可选）         | `~/tools/funasr`                                                  | 独立 env                         | HTTP 50030                |
| ffmpeg             | 系统                                                                | —                              | 二进制                       |

### 8.4 CLI 封装协议（子进程类工具统一）



* 入参：stdin JSON 或 `--input file.json`。

* 出参：stdout 单行结果 JSON；失败 `{ "ok": false, "error": "...", "error_type": "..." }`，退出码非 0。

* 示例：



```
{ "ok": true, "outputs": { "audio_path": "...", "duration_sec": 4.62 }, "meta": { "model": "volcano-tts" } }
```



* 每个脚本支持 `health` 子命令返回 0/1；环境激活在脚本内部完成。



***

## 9. 关键技术决策

### 9.1 人物一致性

角色标准图独立生成、全流程复用；融合阶段以标准图为参考图锁脸 / 锁发型 / 锁服装；提示词显式约束「保持参考图 1 人物不变」。

### 9.2 场景复用

同 `scene_id` 的多个镜头复用同一通过审核的背景资产；变体图仅在需要多图拼接时生成。

### 9.3 FLUX 参考图 ≤4 张



| 用途      | 参考图                      | 数量  |
| ------- | ------------------------ | --- |
| 角色立绘    | 无（文生图）                   | 0   |
| 场景底图    | 无（文生图）                   | 0   |
| 融合图     | 角色标准图 + 场景底图（+ 可选上一镜头构图） | 2–3 |
| 变体 / 重绘 | 上一版融合图 + 角色标准图           | ≤2  |

超限时优先级裁剪：角色标准图 > 场景底图 > 历史构图。FLUX 尺寸每边 16 的倍数，上限按服务实际约束。

### 9.3.1 唇同步必带背景

唇同步产物只是人头层；经 overlay 缝回融合底图原人脸位置，背景 / 身体 / 环境始终来自底图，不产出悬浮头像成片。

### 9.4 进程自启动与内存互斥（24G，D9）

ToolRunner 统一负责重模型进程的**探活、自启动、互斥关停、进程树取消**，业务代码不直接管理进程。

**进程分组**



| 分组              | 成员                                                       | 说明                             |
| --------------- | -------------------------------------------------------- | ------------------------------ |
| `image`（图像推理组）  | FLUX 服务（8000）、qwen-image 代理（50011）、qwen-vl 看图审核代理（50021） | 生图与看图审核同属图像推理，**彼此不同时启动**，同组串行 |
| `heavy`（其他重模型组） | MuseTalk 常驻渲染进程、FLP 进程、（本地 TTS/ASR 等按需）                  | 与生图组互斥                         |
| `light`         | rembg 抠图（onnxruntime）、ffmpeg、云端 HTTP（LLM / 火山 TTS 代理）    | 不强占大模型内存，按自身并发限流               |

**互斥规则**



1. 启动 `image` 组任一进程前：先关停 `heavy` 组所有进程（MuseTalk / FLP 等），等待端口 / 进程释放，再拉起生图服务。

2. 启动 `heavy` 组任一进程前：先关停 `image` 组进程（**flux、qwen-image、qwen-vl 都停**），释放内存后再拉起。

3. 同组内串行：图像推理组同一时刻只跑一个进程（生图与看图审核也不同时）；唇同步常驻进程单实例。

4. 每次关停 / 拉起都记录日志（时间、分组、PID、端口、原因）；关停走进程树优雅终止，超时再强杀。

5. 服务类工具先 `health` 探活，未就绪再自启；进程崩溃由下次调用自愈。

6. TTS 走 video-cutter 云端代理、LLM 走云端，不占本机模型内存，不参与上述互斥。

> 具体内存槽位与关停等待时长，Phase 0 按 24G 实测标定；互斥在 ToolRunner 层实现，对 Adapter 透明。

### 9.5 提示词语言

FLUX 相关提示词英译后送入（复用现有英译思路，新模块内自实现）；剧本 / 拆分镜 / 审核用中文；TTS 文本用中文。本期真人写实，生图提示词统一带负面约束：`anime, cartoon, 3d render, chibi, illustration, doll`（动漫 / 卡通 / 3D/Q 版 / 插画 / 玩偶）。

### 9.6 失败降级矩阵



| 环节      | 降级                         |
| ------- | -------------------------- |
| LLM 扩写  | 原文透传                       |
| LLM 拆分镜 | 重修一次；仍失败按台词行粗切             |
| 生图      | 重试 1 次；失败镜头标记缺图，融合退化为纯场景   |
| TTS     | 默认音色兜底；再失败该镜头 FAILED       |
| 抠图      | 整图进唇同步并告警                  |
| 唇同步     | MuseTalk → FLP → 静态底图 + 音频 |
| 合成      | 保留中间产物便于排查                 |



***

## 10. 提示词与外部依赖核实

### 10.1 剧本扩写（System 要点）

保留笑点反转；补全对白 / 语气 / 情绪 / 动作；对白口语化；控制角色与场景数量；场景用占位符标注；输出指定 JSON。

### 10.2 拆分镜 / 角色 / 场景（System 要点）

输出纯 JSON：`title / genre / global_style / characters[] / scenes[] / shots[]`；`global_style` 本期固定为**真人写实**（真实人物、照片 / 影视质感），不要动漫、卡通、3D、Q 版描述；角色外貌只进 `characters`，`scene_desc` 不写人物长相；`char_id / scene_id` 全局可追溯；镜头含 `shot_type / speaker_id / dialogue / action / emotion / composition / needs_lipsync`。

### 10.3 火山 TTS（经 video-cutter 代理）核实清单（Phase 0 必做）



* 复核 `video-cutter/.env` 的 `VOLC_API_KEY` 与资源 ID `seed-tts-2.0` 可用；底层 `volc_tts.submit_task/query_task/download_audio` 实测通。

* 在 video-cutter 新增**单音色阻塞式代理接口**（复用 `volc_tts`，不改原有批量接口）；确认返回音频文件 / URL 与可探测时长。

* 核对 `volc_speakers.json` 可用音色、`speech_rate/loudness_rate/sample_rate` 支持范围；情绪 / 音高本期不传入。

* 确认音频编码格式与采样率，便于 ffprobe 时长与后续对齐。

* 未核实前不在本项目写死音色 ID 或参数名。

### 10.4 抠图环境（已安装，直接复用）



* 位置：`~/tools/rembg/.venv`（rembg 2.0.88，onnxruntime 1.32.0）；模型 `~/tools/rembg/models/birefnet-general`、`birefnet-general-lite`。

* 调用：venv python 调 rembg API 或 `rembg i` 文件模式；本期真人写实用 `birefnet-general`，lite 备选；动漫模型（isnet-anime 等）本期不下载、不接入。

* 人脸检测：优先复用 digital-human 自带 Haar 级联或 OpenCV DNN；Phase 0 复核精度。

* 不再新建 conda `matting` 环境，不向 `~/tools/rembg` 写业务代码。

### 10.5 审核 Prompt 要点

按资产类型给审核模型明确维度与输出 JSON 契约（§6.3）；上下文带入角色标准图 / 场景底图 / 镜头描述作为一致性参照。



***

## 11. 代码目录（独立子包，D1 默认）



```
~/PycharmProjects/ai-short-video/
├── app/                         # 现有画布工程，本期不改
├── editor/                      # 现有前端，本期不改
├── .venv/                       # 全项目共享虚拟环境（temporalio / sqlalchemy / fastapi / httpx ...）
├── requirements.txt             # 全项目依赖（含 pipeline 新增依赖）
└── pipeline/                # 【新增】代码独立的 MVP 流水线模块
    ├── config/                  # 环境变量、路径、模型名、阈值、并发槽位
    ├── app/
    │   ├── main.py              # FastAPI 入口（提交/查询/审核/取片/资产查看/手动重生成）
    │   ├── api/                 # 路由与 pydantic schema；含 assets 只读查询、regenerate 手动重生成路由
    │   ├── db/                  # SQLAlchemy engine / session / models(pl_*)
    │   ├── domain/              # 剧本/角色/场景/分镜/资产/审核 状态机与服务；含手动重生成编排入口
    │   ├── adapters/            # Llm/Tts/Image/Review/Matting/LipSync/Media/Asr
    │   ├── tools/               # ToolRunner（探活/自启/互斥关停/取消/错误分类）
    │   ├── workflow/            # Temporal Workflow 与 Activity 定义、Worker
    │   ├── prompts/             # 各步提示词模板
    │   ├── web/                 # 【D13】独立轻量开发页（静态 HTML/JS）：资产图浏览 + 审核状态 + 手动重生成按钮
    │   └── common/              # 错误分类、日志、路径、媒体探测
    ├── toolcli/                 # 子进程类工具封装脚本（stdout JSON 协议）
    │   ├── lip/musetalk_runner.py   # 自 digital-human copy，常驻渲染进程
    │   ├── lip/flp.sh
    │   └── matting/segment.sh
    ├── media/                   # 本地中转（gitignore，最终入对象存储）
    ├── tests/                   # 分阶段 pytest 用例与固定验收案例
    ├── .env.example
    └── README.md
```

**跨项目改动边界**



* `pipeline` 不 `import app.*`；依赖统一追加到工程根 `requirements.txt`，装入根 `.venv`，不另建模块 venv。

* `video-cutter`：仅**新增**一个单音色阻塞式 TTS 代理路由，复用其 `volc_tts` 服务；原有接口、路由、表结构尽量不动。

* `ai-writer`：只读其 `.env` 取方舟 LLM 凭证，不改其代码与环境。

* `digital-human`：复制所需 runner / 托管代码到本项目，不在运行时依赖该项目路径。



***

## 12. 开发阶段计划（Phase 0–7，每阶段先分析→计划→开发→验收→暂停确认）

### Phase 0：环境与接口审计（只检查，不开发业务）

**前置：Git 分支（D12）**：开工前确认位于 `story` 分支 —— 不存在则基于当前基线 `git checkout -b story`，已存在则 `git checkout story`；本期所有提交（代码、配置、文档、脚本、迁移）都落在 `story`，不合并 `main`。

**核查项**：独立目录与现有代码；`~/tools` 模型；FLUX/qwen-image 启动方式与真实工作流 / 参考图上限；MuseTalk-MLX 常驻进程真实入参出参（参照 digital-human）；FLP 真实调用；方舟 LLM 凭证（读 `ai-writer/.env`）；**video-cutter 火山 TTS 代理与音色 / 参数**；rembg 模型与人脸检测可用性；ffmpeg/ASR；本机资源与并发上限；PostgreSQL 启动与库表；Temporal 连通性与命名空间。

**产出**：环境审计报告、工具接口报告（含真实参数 / 端口 / 环境）、修订后的开发计划。**完成后暂停，等确认再进 Phase 1。**

### Phase 1：基础业务能力 + Temporal 骨架



* 在工程根 `.venv` 补齐 SQLAlchemy `pl_*` 表；接入 Temporal：连接本机 7233、命名空间 / TaskQueue、独立 Worker 进程、`ProductionWorkflow` 骨架（范本照 `video-cutter/app/temporal/`）。

* 故事创建、扩写、拆分镜、角色 / 场景提取、JSON 校验、持久化、Prompt 管理、`LlmAdapter`；上述步骤包成 Temporal Activity，由 workflow 顺序驱动。

  **验收**：提交故事后，经 Temporal 工作流产出完整结构化剧本 / 角色 / 场景并落库；Worker 进程与 Web UI 可见执行历史。

### Phase 2：角色 / 场景图生产 + 自动审核闭环 + 开发页（D13）

FLUX Adapter；角色标准图、场景背景图；结构化审核；意见→修正 Prompt；自动重生成；最大次数控制；版本管理；审核记录持久化。同步落地**独立开发页**：角色 / 场景资产图与审核状态浏览，单张图 / 场景手动触发重生成并直接替换当前版本（§6.6）。

**验收**：图不通过时按意见重生成，直到通过或达上限；旧版本与审核记录留档；开发页能看到角色 / 场景图与审核意见，点按钮可对指定图重生成并替换当前指向。

### Phase 3：人物场景融合 + 审核

FLUX 多参考图融合；融合图审核与重生成；版本管理；开发页扩展展示镜头融合图并支持手动重生成替换。

**验收**：至少一个角色自然融入一个场景并通过审核；开发页可查看 / 重生成融合图。

### Phase 4：火山语音（video-cutter 代理）+ 时长分析

在 video-cutter 新增单音色阻塞式代理接口（不动原接口）；`TtsAdapter` 经代理调用；角色音色映射；多角色配音；音频存储；ffprobe 时长；Shot 时长回填与运镜 / 拼接决策。

**验收**：每角色出语音，镜头时长按实测音频更新。

### Phase 5：抠图 + 口型驱动

复用 `~/tools/rembg/.venv` 抠图 + Mask + 人脸检测；从 digital-human copy MuseTalk runner 与托管逻辑到本项目，实现 MuseTalk Adapter、FLP 后备；只做嘴动 / 眼神 / 表情，头部静止；口型视频；人物层回贴预备。

**验收**：至少一条与真实语音匹配、头部静止的口型视频。

### Phase 6：Temporal 编排完善

在已接入的 Temporal 骨架上补齐：审核循环的 workflow 编排；分镜 / 角色 / 场景并行（`asyncio.gather` / 子工作流）；Activity 超时与重试调优；任务取消与断点恢复；进度查询（query/signal）；执行历史与业务状态对齐。

**验收**：从故事输入自动跑完全阶段，审核不通过自动重生成；支持并行、取消、失败恢复，进度可在 Web UI 与接口查询。

### Phase 7：最终视频生成

背景合成、运镜、拼接、字幕、音效 / BGM、音画同步、MP4 导出。

**验收**：产出一条可播放的完整短故事视频。

> Phase 2–5 每新增一项能力，都以 Temporal Activity 接入既有
> `ProductionWorkflow`
> ，不另起自研队列；建议落地顺序可按风险微调：Phase 5/6 可先用「底图 + 运镜 + 音频」跑通缝合链路，再叠唇同步；审核闭环仍按 Phase 2 独立验收。



***

## 13. MVP 固定验收案例



* 1 个短故事、**2 个角色、1 个场景、3 个镜头**（≥1 说话镜头，≥1 动作 / 反应镜头）。

* 必须验证：扩写正确；分镜结构正确；角色 / 场景提取正确；角色图 / 场景图 / 融合图生成并过审；语音成功；时长分析正确；抠图成功；口型驱动成功；人物回贴背景成功；镜头拼接成功；成片可播放。

* 重点关注：人物一致性、融合自然度、抠图质量、口型同步、审核准确性、重生成是否真正改善问题。



***

## 14. 配置清单（`pipeline/config` / `.env`）



* 服务：Temporal 地址 / 命名空间 / TaskQueue；PG DSN；对象存储地址与前缀；video-cutter 代理基址。

* 凭证：方舟 LLM 从 `ai-writer/.env` 读取路径与字段；火山 TTS 不经本项目持钥，走 video-cutter 代理。

* 模型：方舟 LLM 模型名；TTS 音色映射；FLUX/qwen-image 地址 / 步数 / 尺寸上限；唇同步主备与驱动；审核模型。

* 阈值：审核最大重试次数；前后置停顿；时长分段阈值；各 Activity 超时 / 重试；分组并发槽位与互斥关停等待时长。

* 路径：各工具工作目录、conda env /venv 解释器、媒体根目录。



***

## 15. 风险与应对



| 风险                   | 影响           | 应对                                                            |
| -------------------- | ------------ | ------------------------------------------------------------- |
| PostgreSQL 当前未运行     | Phase 1 无法落库 | Phase 0 先启动 `pgvector-server` 或重建实例，确认连通                      |
| video-cutter 代理接口未就绪 | Phase 4 阻塞   | Phase 0 复核 `volc_tts` 可用性；新增阻塞式代理路由；未就绪前 `TtsAdapter` 留 mock  |
| rembg 模型 / 边缘质量不佳    | 抠图穿帮         | 真人写实主用 birefnet-general，lite 备选；动漫模型本期不接入                     |
| 24G 内存多模型并发爆内存       | 进程被杀         | §9.4 分组互斥：生图前停 heavy，跑 heavy 前停 flux+qwenimage；Phase 0 实测标定槽位 |
| 唇同步对侧脸 / 大角度失真       | 说话镜头失真       | 抠图保正面头肩；本期头不动；主备切换；退化静态镜头                                     |
| FLUX 跨镜头人物漂移         | 一致性差         | 每镜头带同一标准图参考；提示词锁脸锁服装                                          |
| 审核模型图片输入不被支持         | 审核闭环落空       | `ReviewAdapter` 抽象，先规则占位，后换 VL                                |
| 长台词单镜头割裂             | 观感差          | 超阈值自动切镜 + xfade 拼接                                            |



***

## 16. 给编程工具的执行指令（可直接粘贴）



1. **先切&#x20;**`story`**&#x20;分支（D12）**：`git checkout -b story`（已存在则 `git checkout story`）；本期全部代码 / 配置 / 文档 / 脚本提交到 `story`，不合并 `main`。

2. 先只做 **Phase 0 审计**：核对独立目录、现有代码、`~/tools` 模型、FLUX/qwen-image/MuseTalk/FLP 真实接口、方舟 LLM 凭证来源（ai-writer）、video-cutter TTS 代理、rembg 与人脸检测、ffmpeg/ASR、本机资源；产出审计报告与接口报告，**不写业务代码、不接画布、不装 / 升级已有模型环境**。

3. 所有新代码放在 `pipeline/` 独立子包，`pl_` 表前缀、共享根 `.venv`；不 import 现有画布代码；`ai-writer` 只读凭证不改代码；`video-cutter` 仅新增 TTS 代理路由、原接口不动；业务代码不写进 `~/tools`；已有模型权重与 conda 环境不改动，新增模型按 D14 在 `~/tools` 另起目录 / 独立环境接入。

4. 开发可视化页（D13）由 `pipeline` FastAPI 托管静态页，只做资产浏览 + 手动重生成 / 替换；不接现有 `editor/` 画布，不做编辑器。

5. 工具调用一律走 ToolRunner，禁止业务代码散落 subprocess；ToolRunner 负责探活、自启动、分组互斥关停与生取消；Adapter 面向接口，模型可替换。

6. 编排从 Phase 1 起用 Temporal：外部调用全部包成 Activity，Workflow 只做确定性编排；独立 Worker 进程；范本参照 `video-cutter/app/temporal/`；不自研队列兜底。

7. 唇同步代码自 digital-human 复制到本项目；本期只做嘴动 / 眼神 / 轻微表情，头部静止。

8. 结构化 LLM / 审核输出必须可解析；不允许伪造模型结果、不虚构工具参数、不无限重试。

9. 每次重生成创建新版本，保留失败图与审核记录；大文件与权重不进 Git。

10. 每个 Phase 先分析、再给实施计划、再开发，配套测试与验收；阶段完成更新文档与进度。

11. §3 决策点已确认，可从 Phase 0 开始；Phase 0 报告产出后仍暂停，等确认再进 Phase 1。