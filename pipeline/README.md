# pipeline — 短故事自动成片独立模块

> 设计依据：`docs/design-v4-mvp-pipeline.md`；审计报告：`docs/phase0-audit-report.md`。
> 本模块代码独立：`pl_` 表前缀，不 import 现有 `app/` 画布代码；Python 解释器与全项目共用根目录 `.venv`（外部 rembg / conda 工具环境仍各自独立）。

## 目录

```
pipeline/
├── app/
│   ├── main.py            # FastAPI 入口
│   ├── api/               # 路由与 DTO
│   ├── db/                # SQLAlchemy engine/session/models(pl_*)
│   ├── domain/            # 剧本/角色/场景/分镜 领域服务
│   ├── adapters/          # Llm/Tts/Image/Review/Matting/LipSync/Media/Asr
│   ├── tools/             # ToolRunner（探活/自启/互斥/取消/错误分类）
│   ├── workflow/          # Temporal Workflow/Activity/Worker/启动辅助
│   ├── prompts/           # 提示词模板
│   ├── web/               # 独立开发静态页（D13，Phase 2 落地）
│   └── common/            # 错误分类/JSON 抽取/日志
├── toolcli/               # 子进程类工具封装脚本
├── media/                 # 本地中转（gitignore）
├── tests/
└── .env.example
```

## 环境准备

依赖统一装在工程根目录 `.venv`（见根 `requirements.txt` / `requirements-dev.txt`）：

```bash
cd /Users/liuquan/PycharmProjects/ai-short-video
.venv/bin/pip install -r requirements-dev.txt
cp pipeline/.env.example pipeline/.env
```

方舟 LLM 凭证默认从 `~/PycharmProjects/ai-writer/.env` 读取 `DOUBAO_*`，无需在本模块填写 Key。

## 运行

依赖本机已起：PostgreSQL 5432、Temporal 7233、Redis 6379、asset-store 8083。

```bash
cd pipeline

# API 进程
../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8012

# Worker 进程（另开终端）
../.venv/bin/python -m app.workflow.worker
```

健康检查：`GET http://127.0.0.1:8012/health`

## 当前阶段（Phase 4）

- 建 `pl_*` 表；提交故事后经 Temporal `ProductionWorkflow` 完成「扩写剧本 → 拆分镜/角色/场景 → 角色/场景/融合图 → 镜头配音」，生图每步走审核闭环。
- 生图：FLUX / qwen-image（`IMAGE_PROVIDER` 切换），懒启动 + image 组互斥；融合图以角色标准图 + 场景底图为参考（≤4 张），资产落 `pl_asset` 并上传 asset-store，旧版本与审核记录留档。
- 审核：qwen-vl 看图（`REVIEW_ENABLED=false` 可跳过，候选图自动通过）；不通过按意见重生成，达 `REVIEW_MAX_RETRIES` 上限置 `REVIEW_FAILED`。
- 配音：经 video-cutter 阻塞式火山 TTS 代理（云端，不占本机模型内存）；角色音色按 `voice.voice_id` / 性别映射默认男女音色，主音色失败可兜底；音频落 `pl_asset`(AUDIO)，ffprobe 实测时长回填 `audio_duration_sec / duration_sec`，并按时长定运镜与是否需要多图变体；单镜头失败置 `FAILED`，不中断其他镜头。
- 开发页：`http://127.0.0.1:8012/dev/`，浏览角色 / 场景 / 镜头融合图、配音播放器与时长 / 运镜，支持单张重生成图、单镜头重新配音、批量配音。
- 抠图、唇同步、最终合成在后续 Phase 接入。
