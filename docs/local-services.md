# 本机服务清单

最后核对：2026-12-04。

## 一、业务项目（~/PycharmProjects）

统一约定：Python 项目在项目根目录创建 `.venv`，启动用 `./start.sh`，停止用 `./stop.sh`（若存在）。所有 start.sh 支持 `-p <端口>` 覆盖默认值。

| 项目                   | 默认端口               | 说明                                                                      | 备注 |
| -------------------- | ------------------ | ----------------------------------------------------------------------- | -- |
| **ai-short-video**   | **8010**           | AI 短剧生成，节点画布式 DAG；前端 vite 构建产物由后端同源托管，无独立前端端口                           |    |
| ai-actor             | 8016               | 演员形象生成：图片理解提取特征 → 3D Q 版迪士尼 / 真人风格                                      |    |
| ai-writer            | 8001               | 推理类搞笑喜剧小说写作 Agent（LangGraph + FastAPI + PG）                             |    |
| crawl-image          | 8011               | 网页媒体视频批量抓取下载（从浏览器 Cookie 登录态抓页面）                                        |    |
| crawl-novel          | 8765               | 小说搜索 → 选择章节范围 → 拉取正文入库本机 PG                                             |    |
| digital-human        | 7860               | 数字人成片系统（MuseTalk 模块随主程序启动）                                              |    |
| lrc-studio           | **8028**           | 歌词时间轴检索 + 字幕工坊（目录名已由 lrc-studio-source 改为此）                             |    |
| mlx-embedding-server | 8020               | Apple Silicon 上的 bge-m3 向量服务，OpenAI 兼容接口                                |    |
| ocr-api              | 9003 / 9004 / 9005 | 本地 OCR 编排：rapidocr（行级）/ paddleocr（行级）/ paddle-structure（文档段落化 Markdown） |    |
| video-cutter         | 8026               | 视频/图片/字幕处理 + 代理 CosyVoice 提供 TTS / 声音复刻                                 |    |
| video-shop           | 8300               | 虚拟商品/趣味视频展示 → 微信公众号引流 → 下单 → 云盘交付                                       |    |

## 二、Go 服务（~/GoProjects）

| 项目              | 默认端口     | 说明                                                              | 备注    |
| --------------- | -------- | --------------------------------------------------------------- | ----- |
| **asset-store** | **8083** | 素材存储服务，SeaweedFS S3 兼容接口；部署副本在 `/apps/asset-store`，需同步源码变更后重新编译 |       |
| volc-speech     | **8080** | 火山引擎豆包语音网关（HTTP API + MCP）                                      |       |
| aigc-deploy     | 无端口      | 本机批量构建 & 部署工具（薄包装 Python 脚本）                                    | 测试，废弃 |

## 三、本机 AI 推理 / 工具（~/tools）

### 模型服务

| 服务                | 端口                              | 说明                                                        | 调用方式                                         | 备注                                      |
| ----------------- | ------------------------------- | --------------------------------------------------------- | -------------------------------------------- | --------------------------------------- |
| **qwen-image2.1** | **50010**（后端） / **50011**（代理）   | 图片生成                                                      | **统一走代理 50011**，返回 PNG 流，支持 `format` 参数      | ⚠️ 内存 ≥18G，与 Flux2Klein 互斥，同一时刻只能跑一个    |
| **qwen-vl**       | **50020**（后端） / **50021**（串行代理） | 图片理解                                                      | **统一走代理 50021**，自带全局锁保证单实例串行，图片分析任务排队执行      |                                         |
| CosyVoice         | 50000（WebUI） / 50001（API）       | Fun-CosyVoice3 TTS + 声音复刻                                 | 仅启 API 时 `./start.sh`，同时启两者 `./start.sh all` |                                         |
| mlx‑audio‑plus    | **58000**                       | Fun-CosyVoice3-0.5B-2512（MLX）纯 TTS 服务                     | POST `/v1/audio/speech`，无停止脚本，端口固定           |                                         |
| audio-test        | 8805                            | `mlx_audio.server`                                        | 临时测试用                                        | 测试，废弃                                   |
| Flux2Klein        | **8000**                        | Flux 2.x 本地推理（MLX / Hugging Face Inference Endpoint 后端可选） |                                              | ⚠️ 内存 ≥18G，与 qwen-image2.1 互斥，同一时刻只能跑一个 |
| open-harness      | 无端口                             | CLI 工具（`.venv/bin/oh`）                                    | 直接命令行调用                                      |                                         |

### 基础工具

| 工具         | 端口            | 说明                                           | 调用方式                                                                               | 备注                |
| ---------- | ------------- | -------------------------------------------- | ---------------------------------------------------------------------------------- | ----------------- |
| **FunASR** | **50030**（可选） | 中文语音识别（SenseVoiceSmall + FSMN-VAD + ct-punc） | 默认 CLI；也可启 FastAPI HTTP 服务：`GET /health`、`POST /transcribe`（multipart file 或 path） | ⚠️ 推理全程加锁，不保证并发安全 |
| **rembg**  | 无             | 图片抠图、背景移除、蒙版生成（U²-Net 系列模型）                  | 纯 CLI，直接命令行调用                                                                      | 纯本地推理，无网络依赖       |

### 工具 / 库目录

| 目录                           | 说明                                     | 备注 |
| ---------------------------- | -------------------------------------- | -- |
| PaddleOCR / RapidOCR         | OCR 引擎源码与权重                            |    |
| MuseTalk-data / musetalk-mlx | MuseTalk MLX 版本，已合并进 digital-human 主程序 |    |
| audio-separator              | 音频分离模型                                 |    |
| Pagekin                      | 本地桌面应用（连 Ollama 11434）                 |    |
| elasticsearch                | 配置 / IK 词典（真正运行靠 Docker）               |    |
| apache-tomcat-9.0.120        | Tomcat 9，未常驻，默认端口 8080 / 8443          |    |

### 启停约定

- 所有 AI 推理服务采用 **单实例**，start.sh 内置 PID 文件 + 端口双清理，禁止并行启多份
- 服务默认不常驻。调用失败（连接被拒/超时）时先 `lsof -nP -iTCP:<PORT> -sTCP:LISTEN` 确认，未监听则进目录执行 `./start.sh`，轮询端口就绪后再重试
- 启停配对：`./start.sh` / `./stop.sh`（CosyVoice 停时需带与启动一致的 `API_PORT` / `WEBUI_PORT`）
- 端口段约定：本机推理服务统一落在 **5xxxx** 段

### 大模型互斥（⚠️ 必须停掉对方）

以下两个模型服务可用内存 ≥18G，同一时刻只能跑一个。切换时务必先停对方：

| 模型 A                | 模型 B             | 切换操作                                                                                                 |
| ------------------- | ---------------- | ---------------------------------------------------------------------------------------------------- |
| qwen-image2.1（图片生成） | Flux2Klein（图片生成） | 进对应目录 `./stop.sh` → 确认 `lsof -iTCP:50010 -sTCP:LISTEN` / `lsof -iTCP:8000 -sTCP:LISTEN` 无残留 → 再启目标服务 |

其他模型服务（qwen-vl、CosyVoice、mlx-audio-plus、FunASR）内存占用较低，可与上表中任一模型并行运行（但 FunASR 内部加锁，自身不并发）。

## 四、Docker（/data/docker-compose.yml）

| 服务            | 对外端口                               | 说明                                            | 备注                                              |
| ------------- | ---------------------------------- | --------------------------------------------- | ----------------------------------------------- |
| **pg-server** | **5432**                           | 主 PostgreSQL                                  |                                                 |
| pg-test       | 5433                               | 测试 PostgreSQL                                 |                                                 |
| redis         | 6379                               | 队列 / 锁 / 缓存                                   |                                                 |
| seaweedfs     | 8333 S3 · 8888 Filer · 9333 Master | 对象存储，asset-store 的底层                          |                                                 |
| elasticsearch | 9200 HTTP · 9300 Transport         | 自建镜像 `elasticsearch-ik:8.19.5`，IK 中文分词，未开安全认证 | **默认不启动**（compose profile `elasticsearch`），按需开启 |

常用命令：

```bash
docker compose -f /data/docker-compose.yml up -d           # 默认全部（不含 elasticsearch）
docker compose -f /data/docker-compose.yml --profile elasticsearch up -d elasticsearch  # 按需启动 ES
docker compose -f /data/docker-compose.yml logs -f <服务>  # 日志
docker compose -f /data/docker-compose.yml restart <服务>  # 重启（es 改词典/配置后需要）
```

## 五、常驻服务（非业务 start.sh 启动）

| 服务                    | 端口       | 说明                                                                              | 备注 |
| --------------------- | -------- | ------------------------------------------------------------------------------- | -- |
| **asset-store**（部署副本） | **8083** | `/apps/asset-store/start.sh`，源码在 GoProjects                                     |    |
| Ollama                | 11434    | 大模型本地推理（Pagekin、embedding 等）                                                    |    |
| 本机代理（Clash Verge）     | 7897     | 走外网（GitHub、PyPI、npm、HuggingFace 等）时启用：`export http_proxy=http://127.0.0.1:7897` |    |

## 六、数据库 & 项目关联

| 项目                                                               | 数据库                      | 备注 |
| ---------------------------------------------------------------- | ------------------------ | -- |
| ai-short-video                                                   | short-video              |    |
| ai-writer / ai-actor / digital-human / crawl-novel / crawl-image | 各自独立库，统一走 pg-server 5432 |    |

所有 pg-server 上的库均通过 `docker compose -f /data/docker-compose.yml exec -T pg-server psql` 管理，避免硬编码 host 连接参数。

## 七、端口冲突速记（参考，无备注）

| 端口       | 冲突方                        | 建议                                              |
| -------- | -------------------------- | ----------------------------------------------- |
| **8080** | `volc-speech` / `tomcat-9` | tomcat 未常驻，注意 volc-speech 与 tomcat 同时启动         |
| **8011** | `crawl-image` 写死占用         | ai-short-video 旧前端开发端口也曾用过 8011，现已清理为 8010 同源托管 |

## 八、本机路径红线（/data）

- `/data/` 除 `/data/logs/` 外 **只读**
- 日志、临时文件统一落 `/data/logs/` 或 `/tmp`
- Docker compose 编排 `/data/docker-compose.yml` 只读，改端口/挂载需复制到可写目录修改后 `docker compose up -d` 重建容器（restart 不读 compose 文件）

## 九、代理启用规则

- **外网请求**（GitHub、PyPI、npm、HuggingFace 等）直连超时 → `export http_proxy=http://127.0.0.1:7897 https_proxy=http://127.0.0.1:7897`
- **国内站点**（百度、阿里、腾讯、火山、本机推理服务 5xxxx / 业务项目）直连
- 代理不通先确认 Clash Verge 是否启动，再判定请求失败
