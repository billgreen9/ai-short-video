# AI 短视频节点画布 —— 详细设计

> 状态：设计稿，待确认后开工
> 涉及项目：`ai-short-video`（后端 + 托管前端产物 + `editor/` 前端源码目录）
> 约束：本期不改动 video-cutter 的任何代码

---

## 1. 目标与边界

### 1.1 目标

做一个即梦风格的**节点图生成画布**：

- 画布可拖入文本节点、图片节点、视频节点
- 文本节点连到图片节点，图片节点连到视频节点
- 节点内写提示词，点击节点内的「生成」产出图片 / 视频
- 支持整图执行（一次跑完整个链路，跳过未变更节点）
- 画布状态自动保存，刷新不丢

### 1.2 非目标（本期不做）

- 时间轴剪辑、多轨音频（那是 video-cutter 的职责）
- 多用户 / 权限 / 团队协作
- 移动端适配
- 除已实现的 MiniMax H3 外，其他云端视频大模型（视频节点默认使用 ffmpeg 运镜，付费模型需显式选择）

### 1.3 技术选型（已确认）

| 层 | 选型 |
| --- | --- |
| 前端编辑器 | React 18 + Vite + TypeScript + `@xyflow/react` v12 + Zustand + Tailwind |
| 后端 | FastAPI + psycopg3 连接池 + Redis |
| 数据库 | PostgreSQL（`short-video` 库，表前缀 `sv_`） |
| 素材存储 | asset-store（`http://127.0.0.1:8083`） |
| 图片生成 | qwen-image2.1 代理 `http://127.0.0.1:50011` |
| 视频生成 | ffmpeg 运镜（默认）、Flux、火山方舟、MiniMax H3 官方 API |
| 端口 | 后端 `8010`，前端 dev `8011` |
| 数据库 | PostgreSQL `short-video` 库（表前缀 `sv_`） |

---

## 2. 总体架构

```
┌──────────────────┐   REST + SSE    ┌───────────────────┐   HTTP    ┌──────────────────┐
│  editor (React)  │ ───────────────▶│ ai-short-video     │ ─────────▶│ qwen-image :50011 │
│  Vite / ReactFlow│◀─────────────── │ FastAPI            │           │ qwen-vl    :50020 │
└──────────────────┘   节点状态回流    │ 图存储 + DAG 执行器  │◀─────────│ ffmpeg（本地进程）  │
        ▲                            └───────────────────┘           └──────────────────┘
        │ 构建产物 dist/                       │  │
        └──── StaticFiles /editor ─────────────┘  ├── PostgreSQL（sv_*）
                                                  ├── Redis（队列 + 限流信号量）
                                                  └── asset-store :8083（素材落盘）
```

**核心原则：编辑器只管「图长什么样」和「点了生成」**。所有模型调用、队列、重试、素材落盘都在后端，前端不持有任何 provider 密钥与调用逻辑。

---

## 3. 节点类型契约

前端**不硬编码**端口，全部由 `GET /api/node-types` 返回，动态渲染端口与参数表单。新增节点类型只改后端一处。

### 3.1 注册表结构

```json
{
  "type": "image_gen",
  "label": "图片生成",
  "category": "gen",
  "inputs": [
    { "port": "text", "type": "text", "label": "提示词", "required": false, "maxEdges": 1 }
  ],
  "outputs": [
    { "port": "image", "type": "image", "label": "图片" }
  ],
  "params": [
    { "key": "model",  "label": "模型", "type": "select", "options": ["qwen-image", "doubao"], "default": "qwen-image" },
    { "key": "size",   "label": "尺寸", "type": "select", "options": ["1024x1024", "768x1344", "1344x768"], "default": "1024x1024" }
  ],
  "concurrency": "image"
}
```

字段说明：

- `inputs[].maxEdges`：该端口允许的入边数量，默认 `1`，超过时新连线替换旧连线
- `params[].type`：`select` / `number` / `text` / `boolean`，前端据此类推控件
- `concurrency`：限流分组键，同组共享 Redis 信号量

### 3.2 本期节点清单

| type | 名称 | 输入端口 | 输出端口 | 参数 |
| --- | --- | --- | --- | --- |
| `text` | 文本 | — | `text` | — |
| `image_asset` | 图片素材 | — | `image` | — |
| `image_gen` | 图片生成 | `text` | `image` | model / size |
| `video_asset` | 视频素材 | — | `video` | — |
| `video_gen` | 视频生成 | `image` | `video` | motion / duration / fps / size |

`text` 节点没有生成按钮；`image_asset` / `video_asset` 通过拖文件进画布或节点内上传创建。

### 3.3 连线合法性矩阵

| 源类型 \ 目标端口 | `image_gen.text` | `video_gen.image` |
| --- | --- | --- |
| `text` | ✅ | ❌ |
| `image` | ❌ | ✅ |
| `video` | ❌ | ❌ |

前端 `isValidConnection` 与后端 `services/graph.py` 双重校验，后端为准。

---

## 4. 画布数据模型

### 4.1 graph_json

整图**一次性存 jsonb**，不拆节点表（节点结构会频繁演进，拆表每次都要改 schema）。

```json
{
  "version": 1,
  "viewport": { "x": 0, "y": 0, "zoom": 0.85 },
  "nodes": [
    {
      "id": "n_8f2a",
      "type": "image_gen",
      "position": { "x": 420, "y": 160 },
      "size": { "width": 300, "height": 320 },
      "data": {
        "prompt": "雨夜霓虹街道，赛博朋克，电影感",
        "params": { "model": "qwen-image", "size": "768x1344" }
      }
    },
    {
      "id": "n_3c11",
      "type": "text",
      "position": { "x": 80, "y": 180 },
      "size": { "width": 260, "height": 140 },
      "data": { "prompt": "赛博朋克雨夜" }
    }
  ],
  "edges": [
    {
      "id": "e_1",
      "source": "n_3c11",
      "sourcePort": "text",
      "target": "n_8f2a",
      "targetPort": "text"
    }
  ]
}
```

**运行态（status / output / error）绝不写入 graph_json。** 它们只存在于 `sv_node_run`，前端加载画布时另行拉取每个节点的最新 run。这样自动保存和生成任务互不打架。

### 4.2 节点运行态（前端内存）

```ts
type RunStatus = 'idle' | 'pending' | 'running' | 'succeeded' | 'failed' | 'canceled';

interface NodeRunState {
  nodeId: string;
  runId: number;
  status: RunStatus;
  output?: { url: string; width?: number; height?: number; duration?: number };
  error?: string;
  elapsedMs?: number;
}
```

### 4.3 脏节点判定

```
fingerprint = sha256(
  node_type | 排序后的 params | 节点自身 prompt | 各入边上游节点的输出 fingerprint
)
```

`fingerprint` 存进 `sv_node_run.input_fingerprint`。整图执行时，若该节点最新一次成功 run 的 fingerprint 与当前计算值一致，直接跳过。

上游输出 fingerprint 用「该 run 的 `output.assetHash`」或 `run_id` 参与计算即可，不要求内容哈希（成本高）。

---

## 5. 数据库设计

```sql
-- 画布
CREATE TABLE IF NOT EXISTS sv_graph (
  id           BIGSERIAL PRIMARY KEY,
  title        TEXT NOT NULL DEFAULT '未命名画布',
  graph_json   JSONB NOT NULL DEFAULT '{"version":1,"viewport":{"x":0,"y":0,"zoom":1},"nodes":[],"edges":[]}'::jsonb,
  revision     INT  NOT NULL DEFAULT 1,
  cover_url    TEXT,
  deleted_at   TIMESTAMPTZ,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_sv_graph_list ON sv_graph (id DESC) WHERE deleted_at IS NULL;

-- 节点执行记录（每执行一次一条）
CREATE TABLE IF NOT EXISTS sv_node_run (
  id                BIGSERIAL PRIMARY KEY,
  graph_id          BIGINT NOT NULL REFERENCES sv_graph(id) ON DELETE CASCADE,
  node_id           TEXT   NOT NULL,
  node_type         TEXT   NOT NULL,
  status            TEXT   NOT NULL DEFAULT 'pending',   -- pending/running/succeeded/failed/canceled
  input_fingerprint TEXT,
  inputs            JSONB  NOT NULL DEFAULT '{}'::jsonb, -- { "text": "…", "image": "https://…" }
  params            JSONB  NOT NULL DEFAULT '{}'::jsonb,
  output            JSONB,                               -- { "url": "...", "width": 768, "height": 1344 }
  provider          TEXT,
  provider_task_id  TEXT,      -- MiniMax 等远端异步任务 ID
  provider_status   TEXT,      -- queued/running/succeeded/failed/cancelled
  provider_detail   JSONB,     -- 最近一次远端任务响应，用于恢复下载与排障
  next_poll_at      TIMESTAMPTZ,
  error             TEXT,
  elapsed_ms        INT,
  created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
  started_at        TIMESTAMPTZ,
  finished_at       TIMESTAMPTZ
);

-- 取每个节点最新 run 的主查询
CREATE INDEX IF NOT EXISTS idx_sv_node_run_latest
  ON sv_node_run (graph_id, node_id, id DESC);
-- worker 扫待执行任务
CREATE INDEX IF NOT EXISTS idx_sv_node_run_pending
  ON sv_node_run (id) WHERE status = 'pending';
-- 超时兜底扫描
CREATE INDEX IF NOT EXISTS idx_sv_node_run_running
  ON sv_node_run (started_at) WHERE status = 'running';
-- MiniMax 异步任务到点轮询
CREATE INDEX IF NOT EXISTS idx_sv_node_run_provider_poll
  ON sv_node_run (next_poll_at)
  WHERE status = 'running' AND provider = 'minimax';
```

约定：

- `output.url` 统一存 asset-store 的可访问 URL，不存本地路径
- 不建 `sv_asset` 表，宽高时长等元数据放 `output` / `inputs`；需要素材库时再加
- 画布列表按你的分页规范：只做上一页/下一页，多取 1 条判断 `has_next`，**不执行 `COUNT(*)`**

---

## 6. API 契约

统一前缀 `/api`，错误体统一：

```json
{ "code": "INVALID_EDGE", "message": "文本节点不能连到视频节点的图片输入" }
```

| HTTP | code | 场景 |
| --- | --- | --- |
| 400 | `INVALID_EDGE` / `INVALID_GRAPH` / `CYCLE_DETECTED` | 图结构非法 |
| 404 | `GRAPH_NOT_FOUND` / `NODE_NOT_FOUND` | 资源不存在 |
| 409 | `REVISION_CONFLICT` | 保存时版本冲突 |
| 422 | `MISSING_INPUT` | 必填输入端口未连线 |
| 502 | `PROVIDER_ERROR` | 下游推理服务异常 |

### 6.1 节点类型

```
GET /api/node-types
→ 200 { "items": [ …见 3.1… ] }
```

### 6.2 画布 CRUD

```
GET    /api/graphs?limit=20&before_id=128     # 上一页/下一页，不返回总数
GET    /api/graphs/{id}                        # 含 graph_json
POST   /api/graphs           { "title": "未命名画布" }
PATCH  /api/graphs/{id}      { "title": "雨夜赛博" }
DELETE /api/graphs/{id}                        # 软删，写 deleted_at
```

列表响应：

```json
{
  "items": [
    { "id": 12, "title": "雨夜赛博", "cover_url": "https://…", "revision": 7,
      "updated_at": "2026-12-01T10:20:00+08:00" }
  ],
  "has_next": true,
  "next_before_id": 11
}
```

### 6.3 整图保存（自动保存）

```
PUT /api/graphs/{id}/graph
{
  "revision": 7,             // 客户端持有的版本号
  "graph": { "version": 1, "nodes": [...], "edges": [...], "viewport": {...} }
}
→ 200 { "revision": 8, "updated_at": "..." }
→ 409 { "code": "REVISION_CONFLICT", "message": "画布已在其他窗口被修改" }
```

服务端校验：节点 id 唯一、边端点存在、端口存在且类型合法、无环（有环返回 `CYCLE_DETECTED`）。

### 6.4 单节点生成

```
POST /api/graphs/{id}/nodes/{node_id}/run
{ "force": false }            # true 表示上游未就绪也强制跑（缺输入直接 422）
→ 202 { "run_id": 88, "status": "pending" }
```

服务端行为：解析入边 → 上游有产物则取用、无产物且非 force 则返回 409 `UPSTREAM_NOT_READY` → 计算 fingerprint → 写 run 记录 → 入 Redis 队列。

### 6.5 整图执行

```
POST /api/graphs/{id}/run
→ 202 { "run_group_id": "rg_20261201_abc", "runs": [ { "node_id": "n_8f2a", "run_id": 89 }, … ] }
```

只对「脏且有生成能力」的节点建 run，跳过节点不出现在 `runs` 里。

### 6.6 状态查询与 SSE

```
GET /api/graphs/{id}/runs/latest      # 每个节点最新 run，页面加载时初始化状态用
GET /api/runs/{run_id}                # 单次 run 详情（轮询兜底）
GET /api/graphs/{id}/events           # SSE
```

SSE 帧格式（`text/event-stream`，每 15s 发一次 `: ping` 心跳）：

```
event: node.updated
data: {"graph_id":12,"node_id":"n_8f2a","run_id":88,"status":"running"}

event: node.updated
data: {"graph_id":12,"node_id":"n_8f2a","run_id":88,"status":"succeeded","output":{"url":"https://…/a.png","width":768,"height":1344},"elapsed_ms":8420}

event: node.failed
data: {"graph_id":12,"node_id":"n_8f2a","run_id":88,"error":"qwen-image 连接失败"}
```

前端用 `EventSource` 订阅；断线自动重连（浏览器原生行为），重连后先拉一次 `/runs/latest` 补齐状态。

### 6.7 素材上传

```
POST /api/assets/upload        # multipart/form-data，字段名 file
→ 200 {
  "url": "http://127.0.0.1:8083/assets/tmp/xxx.png",
  "kind": "image",
  "width": 768,
  "height": 1344,
  "duration": null
}
```

服务端流程：落临时目录 → ffprobe 探测宽高/时长 → 上传 asset-store → 返回 URL。视频统一转 H.264 MP4（浏览器不支持 HEVC）。

---

## 7. 执行引擎

### 7.1 流程

```
提交 run
  └─ 校验（端口/必填/上游产物）
      └─ 计算 fingerprint（脏判定）
          └─ INSERT sv_node_run(status=pending)
              └─ Redis 入队 sv:queue:node
                  └─ worker 抢锁（按 concurrency 分组信号量）
                      └─ UPDATE status=running, started_at
                          └─ provider.generate(inputs, params)
                              └─ 产物上传 asset-store
                                  └─ UPDATE status=succeeded, output, elapsed_ms
                                      └─ SSE 推送 node.updated
```

### 7.2 Worker

- 独立进程 / 独立会话启动（`setsid`），主服务重启不打断在跑任务
- 每 2s 轮询，每次最多取 `N=20` 条 pending
- 只处理 `created_at` 在最近 24 小时内的任务，避免历史脏数据
- 启动时兜底：把 `running` 超过 30 分钟的记录置为 `failed`（`error='任务中断'`）

### 7.3 并发控制

沿用 video-cutter 的 Redis 信号量写法：

- 分组键取自节点类型的 `concurrency` 字段（`image` / `video` / `text`）
- `image` 组上限 2，`video` 组上限 2，`text` 组上限 4（可配）
- 抢锁：`INCR sv:sem:image`，超过上限则 `DECR` 并退避重试
- 槽位带 TTL（900s），进程崩溃不会永久占位

### 7.4 Provider 抽象

```python
class Provider(Protocol):
    name: str
    def generate(self, node_type: str, inputs: dict, params: dict) -> dict:
        """返回 {"url": str, "width": int, "height": int, "duration": float|None}"""
```

- `providers/image_qwen.py` → 调 `http://127.0.0.1:50011`，返回 PNG 二进制流，直接存盘再传云盘
- `providers/video_ffmpeg.py` → 见第 8 节
- `providers/video_minimax.py` → MiniMax H3 官方 API，拆分 submit/query/download，见 8.4
- `providers/text_stub.py` → 文本节点不调模型，直接把 prompt 透传（后续接 LLM 再做润色）

> 注意：qwen-image 代理返回的是**二进制图片流**，不能按 JSON 解析；任务状态写库前需清洗 NUL 字节，否则 PostgreSQL 写入失败（video-cutter 已踩过这个坑）。

---

## 8. 视频节点：ffmpeg 运镜方案

### 8.1 参数

| 参数 | 取值 | 默认 |
| --- | --- | --- |
| `motion` | `zoom_in` / `zoom_out` / `pan_left` / `pan_right` / `pan_up` / `pan_down` | `zoom_in` |
| `duration` | 3–10 秒 | 5 |
| `fps` | 24 / 30 | 30 |
| `size` | 输出尺寸，默认跟随输入图 | 输入尺寸对齐到偶数 |

### 8.2 滤镜实现

先 `scale` 到目标尺寸 **2 倍**再 `zoompan`，可显著减少运镜抖动；用 `on`（输出帧序号）做线性插值，不用 `zoom+0.001` 逐帧累加（累加在不同 ffmpeg 版本上表现不一致）。

```bash
# zoom_in：缓慢推近到 1.15 倍
ffmpeg -y -loop 1 -i in.png -t 5 -r 30 \
  -vf "scale=1536:2688,zoompan=z='1+0.15*on/150':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=768x1344:fps=30,format=yuv420p" \
  -c:v libx264 -crf 20 -preset medium -movflags +faststart out.mp4

# pan_left：横向平移
ffmpeg -y -loop 1 -i in.png -t 5 -r 30 \
  -vf "scale=1536:2688,zoompan=z='1.1':x='(iw-iw/zoom)*on/150':y='ih/2-(ih/zoom/2)':d=1:s=768x1344:fps=30,format=yuv420p" \
  -c:v libx264 -crf 20 -preset medium -movflags +faststart out.mp4
```

编码参数与 video-cutter `app/config.py` 保持一致：`libx264` / `yuv420p` / `crf 20` / `preset medium`，加 `+faststart` 保证 Web 端秒开。

### 8.3 兜底逻辑

- 输出尺寸必须为偶数（`scale=trunc(iw/2)*2:trunc(ih/2)*2`）
- ffmpeg 进程加 180s 超时，超时 kill 并置 `failed`
- 失败时保留 stderr 尾部 500 字符进 `error` 字段，方便前端展示

### 8.4 MiniMax H3 官方 API 异步对接（已实现）

#### 8.4.1 边界与代码职责

MiniMax 对接全部位于 Python 后端，与 `editor/` 分离；前端不持有密钥，也不使用 TypeScript 直接请求 MiniMax。

| 文件 | 职责 |
| --- | --- |
| `app/services/providers/video_minimax.py` | 官方 API 请求、参数校验、首尾帧组装、错误解析、视频下载 |
| `app/services/executor.py` | 解析画布输入，拆分 H3 的提交、查询与完成三个阶段 |
| `app/workers/node_worker.py` | 非阻塞提交与到点轮询，回写最终产物 |
| `app/services/runs.py` | `sv_node_run` 的远端任务状态持久化与到期任务查询 |
| `app/api/runs.py` | 向前端/SSE 返回 `provider_task_id`、`provider_status` |
| `sql/schema.sql` | 异步任务字段与轮询索引的幂等建表/升级 |

#### 8.4.2 配置

配置放项目根目录 `.env`，该文件已在 `.gitignore` 中，不得提交真实密钥：

```bash
MINIMAX_API_KEY=真实密钥
# 以下均有默认值，通常无需配置
MINIMAX_BASE_URL=https://api.minimax.cn
MINIMAX_VIDEO_MODEL=MiniMax-H3
MINIMAX_VIDEO_POLL_SECONDS=10
MINIMAX_VIDEO_TIMEOUT=3600
```

修改后执行 `./start.sh -p 8010`，同时重启 API 与独立 worker。

**ID 与配置的边界：**`MINIMAX_API_KEY` 是长期配置；`sv_node_run.id` 是项目内部任务 ID；`provider_task_id` 是 MiniMax 返回的远端任务 ID。手动 curl 示例里的 `MINIMAX_TASK_ID` 仅是当前 shell 的临时变量，不属于项目配置，也不是异步任务的存储位置。

#### 8.4.3 官方接口与输入契约

| 操作 | 官方接口 |
| --- | --- |
| 创建任务 | `POST https://api.minimax.cn/v2/video_generation` |
| 查询任务 | `GET https://api.minimax.cn/v2/query/video_generation/{task_id}` |

视频节点选择 `params.engine=minimax_h3`，默认使用官方模型 ID `MiniMax-H3`，可通过 `MINIMAX_VIDEO_MODEL` 覆盖。

| 参数 | 规则 |
| --- | --- |
| `prompt` | 必填，节点提示词与上游文本拼接，最多 7000 字符 |
| `duration` | 4～15 秒整数 |
| `resolution` | `768P` / `2K`；旧画布 `480P` / `720P` / `1080P` 自动映射为 `768P` |
| `ratio` | `21:9` / `16:9` / `4:3` / `1:1` / `3:4` / `9:16` |
| 图片输入 | 0 张为文生视频；1 张为 `first_frame`；2 张依次为 `first_frame`、`last_frame`；超过 2 张报错 |

图生视频的输出比例由输入图片决定，不向官方传固定 `ratio`。公网图片直接传 URL；localhost、私网 IP 等 MiniMax 无法访问的图片由 Python 下载并转换为 data URL。

#### 8.4.4 异步任务流程

```text
POST 单节点运行
  → INSERT sv_node_run(status=pending)
  → 接口立即返回 202，不等待视频生成
  → worker 领取任务，UPDATE status=running
  → Python 调 MiniMax 创建接口
  → 保存 provider='minimax'、provider_task_id、provider_status='queued'、next_poll_at
  → 释放 video 并发槽位，不阻塞其他节点
  → worker 每轮扫描 next_poll_at 到期的 running 任务
  → 查询 MiniMax，保存 provider_status/provider_detail，并安排下次轮询
  → succeeded：先保存远端成功响应，再下载视频、ffprobe、上传 asset-store
  → UPDATE status=succeeded、output、elapsed_ms、finished_at
  → SSE 将最终状态推送给画布
```

项目内部 `status` 与 MiniMax `provider_status` 分开存储：远端排队/生成期间，内部任务保持 `running`；远端失败、取消或本地下载上传失败时，内部任务进入 `failed` 并记录 `error`。

#### 8.4.5 PostgreSQL 持久化

任务存于 `short-video` 库的 **`sv_node_run`** 表，`sv_graph` 只保存画布结构，不保存运行态。

| 字段 | 用途 |
| --- | --- |
| `id` | 项目内部 run ID |
| `provider` | MiniMax 任务固定为 `minimax` |
| `provider_task_id` | MiniMax 返回的 `task_id`，重启后继续查询的依据 |
| `provider_status` | `queued` / `running` / `succeeded` / `failed` / `cancelled` |
| `provider_detail` | 最近一次完整查询响应；成功时含 `content.url` |
| `next_poll_at` | 下次查询时间，配合部分索引扫描 |
| `output` | 最终 asset-store 视频 URL、宽高、时长、模型、比例等 |
| `error` / `elapsed_ms` | 失败原因与包含异步等待在内的总耗时 |

普通同步任务仍按 `RUN_STALE_SECONDS` 做中断清理；已有 `provider_task_id` 的异步任务由 `MINIMAX_VIDEO_TIMEOUT` 单独控制，不会被普通 30 分钟 stale 规则误杀。

#### 8.4.6 重启恢复与完成阶段

- worker 重启后从 PostgreSQL 查询 `provider='minimax'`、`status='running'` 且已到 `next_poll_at` 的任务，不重新创建 MiniMax 任务。
- 查询到远端成功后，先把含 `content.url` 的响应写入 `provider_detail`，再执行下载和上传；若 worker 在该阶段退出，重启后可利用已保存的地址继续完成，无需重新提交。
- 默认每 10 秒查询一次，避免频繁请求官方接口；默认 3600 秒仍未完成则标记失败。
- H3 等待期间不占用 Redis `video` 并发槽，避免慢任务阻塞 ffmpeg 等本地视频任务。

#### 8.4.7 查询响应与最终产物

`GET /api/runs/{run_id}`、节点最新状态接口和 SSE 均额外返回：

```json
{
  "run_id": 88,
  "status": "running",
  "provider": "minimax",
  "provider_task_id": "424010985738629",
  "provider_status": "running"
}
```

成功后的 `output` 示例：

```json
{
  "kind": "video",
  "url": "https://asset-store.example/canvas/video.mp4",
  "width": 1920,
  "height": 1080,
  "duration": 5.0,
  "engine": "minimax_h3",
  "model": "MiniMax-H3",
  "task_id": "424010985738629",
  "resolution": "768P",
  "ratio": "16:9"
}
```

#### 8.4.8 测试约定与手动验证

遵循 `.cursor/rules/minimax-testing.mdc`：MiniMax 自动化测试暂时全部跳过，H3 只手动测试；开发或自动化验证需要视频时，用 ffmpeg 临时生成运镜视频，产物放 `tmp/` 并在验证后清理。

手动测试时先在当前 shell 加载 `.env`，再调用官方接口：

```bash
set -a
source .env
set +a

curl --request POST \
  --url 'https://api.minimax.cn/v2/video_generation' \
  --header "Authorization: Bearer ${MINIMAX_API_KEY}" \
  --header 'Content-Type: application/json' \
  --data '{
    "model": "MiniMax-H3",
    "content": [{"type":"text","text":"清晨海边，镜头缓慢推进"}],
    "resolution": "768P",
    "duration": 4,
    "ratio": "16:9"
  }'

# 将 <task_id> 替换为创建接口的真实返回值
curl --request GET \
  --url 'https://api.minimax.cn/v2/query/video_generation/<task_id>' \
  --header "Authorization: Bearer ${MINIMAX_API_KEY}"
```

官方文档：[创建任务](https://platform.minimaxi.com/docs/api-reference/video-generation-v2-create)、[查询任务](https://platform.minimaxi.com/docs/api-reference/video-generation-v2-query)。

---

## 9. 前端架构

### 9.1 目录

前端源码放在 `ai-short-video/editor/`，作为该仓库内的前端子项目（不单独建仓库），构建产物输出到 `ai-short-video/static/editor/`。

```
ai-short-video/
├── app/                             # 后端
├── editor/                          # 前端源码（npm 项目，独立 package.json）
├── static/editor/                   # 构建产物（.gitignore，不入库）
├── docs/design.md
└── start.sh / stop.sh

editor/
├── src/
│   ├── main.tsx
│   ├── App.tsx
│   ├── pages/CanvasPage.tsx
│   ├── components/
│   │   ├── NodePalette.tsx          # 左侧节点面板，HTML5 drag 源
│   │   ├── RunBar.tsx               # 整图执行 / 进度
│   │   ├── NodeInspector.tsx        # 右侧参数面板（可选）
│   │   └── nodes/
│   │       ├── TextNode.tsx
│   │       ├── ImageGenNode.tsx
│   │       ├── VideoGenNode.tsx
│   │       └── AssetNode.tsx        # 图片/视频素材通用
│   ├── store/editorStore.ts         # Zustand
│   ├── lib/
│   │   ├── api.ts                   # fetch 封装 + 错误码映射
│   │   ├── sse.ts                   # EventSource 管理
│   │   ├── nodeTypes.ts             # 注册表类型定义
│   │   └── validate.ts              # isValidConnection 规则
│   └── styles/index.css
├── vite.config.ts                   # base:'/editor/'，dev proxy /api → :8010
└── package.json
```

### 9.2 Store 结构

```ts
interface EditorState {
  graphId: number | null;
  revision: number;
  nodes: Node<NodeData>[];
  edges: Edge[];
  runs: Record<string, NodeRunState>;   // nodeId → 运行态
  saving: 'idle' | 'saving' | 'conflict';
  // actions
  onNodesChange / onEdgesChange / onConnect
  saveGraph(): Promise<void>;
  runNode(nodeId: string): Promise<void>;
  runAll(): Promise<void>;
}
```

### 9.3 关键实现点

1. **连线校验**：`isValidConnection` 读端口类型比对；同端口已有入边时先删旧边再连新边（`maxEdges=1`）
2. **自动保存**：`onNodesChange`/`onEdgesChange`/prompt 输入 → debounce 800ms → `PUT /graph`；`409` 时顶部横幅提示「画布已在别处修改」，给「重新加载」按钮
3. **拖入建节点**：左侧面板 `dragstart` 带 `type`；画布 `onDrop` 用 `screenToFlowPosition` 换算坐标建节点。系统文件拖入 → 上传 → 建 `image_asset` / `video_asset`
4. **视频节点性能**：只渲染首帧缩略图（`<img>`），点击才弹全屏 lightbox 播放 `<video>`。绝不在列表里同时挂多个 `<video>`
5. **撤销重做**：React Flow 的事件是 patch 流，用 `zundo` 包一层 Zustand 即可；节点内 `textarea` 的输入需自己 debounce 进快照
6. **状态徽标**：节点右上角显示 `pending/running/succeeded/failed`，失败时 hover 展示 error
7. **SSE 生命周期**：进入画布页 `new EventSource`，离开 `close()`；重连后拉 `/runs/latest` 对齐

### 9.4 部署形态与跨域

| 形态 | 前端地址 | 后端地址 | 浏览器视角 | 处理方式 |
| --- | --- | --- | --- | --- |
| 开发 | `localhost:8011` | `127.0.0.1:8010` | 有跨域 | Vite dev proxy 转成同源，后端不配 CORS |
| 生产（推荐） | `127.0.0.1:8010/editor` | `127.0.0.1:8010/api` | 同源 | 零配置，无需 CORS |
| 分离部署（备用） | 独立域名 | 独立域名 | 有跨域 | FastAPI `CORSMiddleware` 白名单 |

**开发期用代理，不用 CORS**（`editor/vite.config.ts`）：

```ts
export default defineConfig({
  base: '/editor/',
  server: {
    port: 8011,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8010', changeOrigin: true },
    },
  },
  build: { outDir: '../static/editor', emptyOutDir: true },
});
```

代理后浏览器只看到 `localhost:8011/api`，SSE（`EventSource`）同样走代理，无需额外 CORS 头。

**生产期同源**：FastAPI 同时托管 `/editor` 静态页和 `/api`，浏览器认为完全同源，CORS 问题不存在。这也是推荐形态。

**只有分离部署时才配 CORS**（且仅 dev/内网，不写 `*`）：

```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8011", "http://127.0.0.1:8011"],  # 具体来源
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type"],
    allow_credentials=False,   # 不用 cookie，别开 credentials
)
```

两个容易踩的坑：

1. **SSE 被缓冲**：Vite proxy 与后续 nginx 都要关掉响应缓冲/压缩，否则状态会卡住一次性吐出来。FastAPI 侧 SSE 响应加 `Cache-Control: no-cache` + `X-Accel-Buffering: no`。
2. **asset-store 的媒体资源**：`<img>` / `<video>` 加载 8083 的素材不需要 CORS；但一旦要用 canvas 取像素（导出、截图、合成），就会因跨域污染报错，届时需给 asset-store 加 `Access-Control-Allow-Origin`。

- 开发：`npm run dev` → `http://localhost:5173`，proxy `/api` → `http://127.0.0.1:8010`
- 生产：`npm run build` → 直接输出到 `../static/editor/`，FastAPI `StaticFiles(directory="static/editor", html=True)` 挂 `/editor`
- video-cutter 侧只加一个入口链接（独立页面，符合既有约定），不改其代码

---

## 10. 部署与脚本

`start.sh` 按本机规范实现：

1. `-p <端口>` / `-h`，端口校验，优先级 `-p > PORT > 8010`
2. 后端 venv：`.venv`（Python 3.12），`pip install -r requirements.txt`
3. 前端构建：`cd editor && npm install && npm run build`，产物同步到 `static/editor`
4. 清理旧 PID + 端口占用兜底
5. 启动 worker（独立会话）→ 启动 uvicorn（`--host 0.0.0.0 --port $PORT`）
6. 控制台打印访问地址 `http://localhost:<PORT>/editor`

`stop.sh`：按 PID 文件 → 端口兜底 → 独立会话 worker 三层清理。

前端调试单独用 `editor/start.sh` / `editor/stop.sh`（默认 8011，`-p` 可改）：Vite 绑 `127.0.0.1`，`/api` 代理到 8010，PID 记录在 `editor/.dev.pid`。

根目录 `start.sh` 默认 `HOT=1`：后端 `uvicorn --reload`，前端 `vite build --watch`，改完代码刷新浏览器即生效；`HOT=0` 关闭热更新（此时按源码与产物的 mtime 判断是否重建）。worker 不随代码自动重启，避免打断正在执行的任务。

---

## 11. 里程碑与验收

| 阶段 | 内容 | 验收标准 |
| --- | --- | --- |
| M1 骨架 | 建表、图 CRUD、节点类型注册表；编辑器拖 4 类节点、连线、自动保存 | 新建画布 → 拖 text/image_gen/video_gen → 连两条线 → 刷新页面节点位置、连线、提示词全在，revision 递增 |
| M2 图片链路 | text→image 接 qwen-image，单节点生成 + SSE | 点生成，节点状态 idle→running→succeeded，节点内出现图片，耗时显示正确 |
| M3 视频链路 | image→video ffmpeg 运镜 | 点生成产出 mp4，可点击播放，时长与参数一致 |
| M4 整图执行 | 拓扑排序、脏节点跳过、并发限流 | 第二次整图执行时未改动的节点出现在「跳过」列表，不改动不重跑 |
| M5 资产与历史 | 素材库、run 历史、失败重试、耗时统计 | 失败节点可一键重试；能查到某节点历次 run |

---

## 12. 风险与待定

1. **视频真模型**：MiniMax H3 已采用 DB 持久化的非阻塞轮询（见 8.4）；即梦/可灵等其他异步 provider 应复用该模式，不得在 worker 内长时间阻塞等待
2. **图片生成质量**：qwen-image2.1 是本地服务，单实例串行，图片节点并发上限只能 1–2，否则排队变长
3. **大文件上传**：视频素材可能几十 MB，需给 `POST /api/assets/upload` 配 `max_upload_size` 与超时
4. **多输入端口**：本期所有输入端口 `maxEdges=1`，若后续要做「多图参考视频」，需扩展 `inputs` 为数组并在 fingerprint 计算中排序
5. **鉴权**：本期单用户本地运行，不做登录；若将来部署公网需加 token
6. **撤销重做的边界**：产物图片/视频会进快照，需在快照里只存 URL 不存二进制，避免内存膨胀
