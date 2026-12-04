# pipeline — 短故事自动成片独立模块

> 设计依据：`docs/design-v4-mvp-pipeline.md`；审计报告：`docs/phase0-audit-report.md`。
> 本模块完全独立：自带 venv、`pl_` 表前缀，不 import 现有 `app/` 画布代码。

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
├── .env.example
└── requirements.txt
```

## 环境准备

```bash
cd pipeline
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
```

方舟 LLM 凭证默认从 `~/PycharmProjects/ai-writer/.env` 读取 `DOUBAO_*`，无需在本模块填写 Key。

## 运行

依赖本机已起：PostgreSQL 5432、Temporal 7233、Redis 6379、asset-store 8083。

```bash
# API 进程
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8012

# Worker 进程（另开终端）
.venv/bin/python -m app.workflow.worker
```

健康检查：`GET http://127.0.0.1:8012/health`

## 当前阶段（Phase 1）

- 建 `pl_*` 表；提交故事后经 Temporal `ProductionWorkflow` 完成「扩写剧本 → 拆分镜/角色/场景」并落库。
- 生图、审核闭环、TTS、抠图、唇同步、合成在后续 Phase 接入。
