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

日常启动走项目根目录的单端口合并入口（画布后端 + 管线同进程，worker 随进程起线程）：

```bash
cd /Users/liuquan/PycharmProjects/ai-short-video
./start.sh    # 站点首页 http://localhost:8010/，工作台 /studio/
```

独立开发管线时才单独跑（页面配合 webapp 的 Vite dev，代理已指向 8010/8012 可改）：

```bash
cd pipeline
../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8012
```

健康检查：`GET http://localhost:8010/health`（独立模式为 `http://127.0.0.1:8012/health`）

## 当前阶段（Phase 7）

- 建 `pl_*` 表；提交故事后经 Temporal `ProductionWorkflow` 完成「扩写剧本 → 拆分镜/角色/场景 → 角色/场景/融合图 → 镜头配音 → 抠图 / 唇同步 → 最终渲染成片」，生图每步走审核闭环。
- 生图：FLUX / qwen-image（`IMAGE_PROVIDER` 切换），懒启动 + image 组互斥；融合图以角色标准图 + 场景底图为参考（≤4 张），资产落 `pl_asset` 并上传 asset-store，旧版本与审核记录留档；默认 480p 级尺寸（角色 480×640，场景/融合 640×480），上限不超过 1024。
- 审核：qwen-vl 看图（`REVIEW_ENABLED=false` 可跳过，候选图自动通过）；不通过按意见重生成，达 `REVIEW_MAX_RETRIES` 上限置 `REVIEW_FAILED`；VL 不可用时降级规则占位通过，不阻塞链路。
- 配音：经 video-cutter 阻塞式火山 TTS 代理（云端，不占本机模型内存）；角色音色按 `voice.voice_id` / 性别映射默认男女音色，主音色失败可兜底；音频落 `pl_asset`(AUDIO)，ffprobe 实测时长回填 `audio_duration_sec / duration_sec`，并按时长定运镜与是否需要多图变体；单镜头失败置 `FAILED`，不中断其他镜头。
- 抠图 / 唇同步（人工卡点，`HUMAN_REVIEW_GATES=true`）：rembg（独立 venv 子进程，light 组）出人物 RGBA + mask + bbox，落 `MATTE`（待审）；runner 子进程内 YuNet 出多人脸候选框、DWPose 关键点标定主说话脸，落 `FACEBOX` 框线叠加图与 `FACECROP` 裁脸预览（待审）；页面可在候选脸间重选（`POST /shots/{id}/facebox/select`）或人工改框（`PUT /shots/{id}/facebox`）并重出裁脸；三步产物人工「通过」后，页面人工点「生成口型视频」才跑 MuseTalk-MLX 常驻 runner（heavy 组，串行互斥），落 `TALKING`。关闭卡点则退回旧的自动一口气跑完（中间产物自动通过）。抠图失败降级整图入唇同步；唇同步失败降级静态底片视频（标记 `fallback`），不中断其他镜头。
- 编排（Phase 6）：角色图 / 场景图并行调度（Runner 组锁保证实际生图串行）；进度经 Temporal Query 暴露 `/stories/{id}/progress`；支持 `/stories/{id}/cancel` 取消工作流；Activity 指数退避重试，输入非法 / 取消类错误不重试；断点恢复时已通过的图 / 配音 / 口型 / CLIP / 成片资产自动复用；失败兜底落库 `FAILED`。
- 最终渲染（Phase 7）：逐镜头产出 `CLIP`——标准化 640×480 / 25fps，运镜（`slow_push` 缓推 / `static`），台词字幕烧录（CJK 字体、描边），台词音频混流并按前后置停顿对齐，空台词镜头补静音轨；按 sequence `concat` 导出 `FINAL` H.264/AAC MP4，上传 asset-store 并回写 `story.final_video_url`、状态 `COMPLETED`；非 force 复用已通过的 CLIP / 成片。BGM 与多图 `xfade` 本期预留配置、默认关闭。
- 开发页：`http://127.0.0.1:8012/dev/`，浏览角色 / 场景 / 镜头融合图、配音播放器与时长 / 运镜、口型视频、镜头 CLIP、成片播放器与降级标记，支持取消任务、单张重生成图、单镜头重新配音 / 口型、批量配音 / 口型、一键导出成片。
