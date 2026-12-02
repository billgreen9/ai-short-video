# AI 短视频画布 V2 —— 图片 / 视频节点生成链路产品设计

> 状态：设计稿，待评审后开工
> 适用项目：`ai-short-video`（FastAPI 后端 + `editor/` React 画布）
> 上游文档：`docs/design.md`（V1 骨架与画布基础，本文只覆盖 V2 增量）
> 本文目标：把「中文提示词 → 合格英文提示词 → 本地生图 → 图生视频」这条主链路，连同**严格成本控制**，落到可开发的粒度。

---

## 1. 现状盘点（基于代码事实，非猜测）

先把读代码得到的结论摆出来，作为设计的地基。标 ✅ 是已具备、⚠️ 是半成品、❌ 是缺失。

### 1.1 已经具备 ✅

| 能力 | 位置 | 说明 |
| --- | --- | --- |
| 无限画布 / 拖拽 / 连线 / 自动保存 / revision 冲突 | `editor/src/pages/CanvasPage.tsx`、`store/editorStore.ts` | React Flow v12 + Zustand，节点类型由 `/api/node-types` 动态渲染 |
| 生成浮层 Composer（参考图 / 提示词 / 模型 / 比例 / 分辨率 / 时长） | `editor/src/components/MediaComposer.tsx` | 图片、视频节点共用；面板随节点平移缩放 |
| 节点类型注册表 | `app/services/node_specs.py` | `image_gen` 已含 `model: flux / qwen-image2.1`；`video_gen` 已含 `engine: flux / volcano / minimax_h3 / ffmpeg` |
| 图校验 / 拓扑排序 / 脏节点指纹 | `app/services/graph.py` | `build_fingerprint` 用 prompt+params+asset+上游 run id |
| 串行队列 / 分组并发 / 断点续跑 | `app/services/queue.py`、`workers/node_worker.py` | image 组并发 1，video 组并发 2；SSE 回流状态 |
| 本地 flux 生图 provider | `app/services/providers/image_flux.py` | 调 `127.0.0.1:8000` `/v1/images/generations|edits`，PNG 流 |
| 本地 qwen-image2.1 provider | `app/services/providers/image_qwen.py` | 调 `127.0.0.1:50011`，支持中文；可自动拉起 |
| ffmpeg 运镜 / 形变 / 拼接 | `app/services/providers/video_ffmpeg.py` | 6 种 zoompan + `morph`（双帧 xfade）+ `concat` |
| flux 视频（目标帧 + 形变） | `app/services/providers/video_flux.py` | 本地，无 API 费用 |
| 火山方舟 Seedance（阻塞轮询） | `app/services/providers/video_ark.py` | `ARK_API_KEY` 已配置 |
| MiniMax H3 异步 provider 与执行链路 | `app/services/providers/video_minimax.py`、`executor.py`、`workers/node_worker.py` | `submit/query/task_error/download` 齐全；worker 提交后释放槽位并续轮询，已完成基础接线 |
| 异步任务续轮询的 DB 支撑 | `sql/schema.sql`、`services/runs.py` | `provider_task_id / provider_status / next_poll_at` 字段与 `mark_provider_submitted / due_provider_runs / update_provider_task` 已就绪 |

### 1.2 关键缺口 ❌ / ⚠️（本设计要解决的三件事）

1. **❌ flux 收到的是中文提示词，违反其硬性契约。**
   `executor._run_image()` 把 `_compose_prompt()` 的中文原文直接传给 `image_flux.generate()`。而 flux2klein 服务/技能明确要求**提示词必须英文**（脚本会拦截 CJK），否则报错或画质不可用。当前 flux 生图链路实际上是不通的。
2. **❌ qwen-vl 完全没有接入。**
   `docs/design.md` 架构图里画了 qwen-vl:50020，但全仓库无任何调用。用户要求的「中文 → 合格英文提示词」翻译能力缺失。
3. **❌ 没有任何成本控制。**
   无预估、无预算闸门、无账本；`MINIMAX_API_KEY` 未配置（`.env` 只有 `ARK_API_KEY`）；付费与免费引擎在 UI 上没有任何区分，用户可能误触产生费用。

### 1.3 必须尊重的既有约束

- **flux 与 qwen-image 严格互斥**：两者各占约 16GB / 9.6GB 内存，同一时刻只能跑一个（技能层用共享锁+服务状态文件强制）。后端 `image` 并发组目前=1，天然串行，但**不能让 provider 在对方运行时自动拉起自己**，否则冲突。
- **qwen-vl 独立**：`50020` 服务 + `50021` 串行代理（全局锁），与图片模型不互斥，但与自身其它推理请求串行。
- **flux 尺寸**：每边须为 16 的倍数，默认 640x360（对齐 640x352），上限 1024（`normalize_flux_size` 已处理）。
- **qwen-image 提示词**：中英文均可，原生支持中文——这是它相对 flux 的优势，应保留「不翻译直接生图」的能力。

---

## 2. 产品目标与设计原则

### 2.1 目标

让用户在画布上用**中文自然语言**完成一条完整短视频链路：

```
中文提示词 ──英译──▶ 合格英文提示词 ──生图──▶ 图片节点 ──运镜/大模型──▶ 视频节点 ──▶ 成片
```

并在全过程中把**本地免费能力设为默认、付费能力设为显式特权**，做到「成本可见、可预期、可拦截」。

### 2.2 设计原则

| 原则 | 含义 | 落地 |
| --- | --- | --- |
| **本地优先** | 默认走本机 flux / ffmpeg，零 API 费用 | 生图默认 flux、视频默认 ffmpeg；付费引擎需显式切换 |
| **成本可见** | 任何可能产生费用的操作，事前显示估算 | Composer 成本条 + 二次确认 |
| **过程透明** | 翻译结果、实际使用的引擎/提示词全部可见可改 | 翻译面板展示英文，可编辑后重生成 |
| **不重复扣费** | 缓存与续轮询，失败重试先查任务状态 | 翻译缓存 + run 指纹 + `provider_task_id` 复用 |
| **可降级** | 付费失败自动可用免费方案兜底 | minimax 失败提示一键切 ffmpeg |

---

## 3. 核心用户旅程

### 3.1 主路径（推荐，零成本）

1. 双击画布 → 建「文本」节点，输入中文：`雨夜霓虹街道，赛博朋克，一个撑伞的女人背影，电影感`
2. 文本节点的输出 `+` → 建「图片」节点并自动连线
3. 图片节点 Composer：模型选 **Flux 本地**（默认）→ 点「翻译为英文」→ 看到优化后的英文提示词，可微调
4. 点生成 → 本地 flux 出图，节点内显示图
5. 图片节点输出 `+` → 建「视频」节点并自动连线
6. 视频节点 Composer：引擎选 **ffmpeg 运镜**（默认，免费）→ 运镜选「推近」→ 生成
7. 得到 5s 竖屏视频 → 连到「时间线」节点拼接 → 成片

### 3.2 增强路径（付费，受控）

在第 6 步，若用户对 ffmpeg 的「平移/推近」表现不满意：
- 视频节点引擎切到 **MiniMax H3** → Composer 显示成本估算与「今日已用/剩余额度」→ 勾选「我确认使用付费引擎」→ 点生成
- run 进入异步态：显示 `已提交 → 生成中(轮询) → 完成`，SSE 推进度
- 失败不重复扣费，可按「用 ffmpeg 重做」降级

> 设计取舍：把免费路径做成「默认且顺滑」，付费路径做成「显式且多一道确认」，是成本控制的交互基石。

---

## 4. 节点模型与画布契约（增量）

### 4.1 节点类型调整

| type | 变化 | 说明 |
| --- | --- | --- |
| `text` | 不变 | 中文提示词载体 |
| `image_gen` | 参数扩展 | 新增 `translate`（是否英译）、`prompt_en`（翻译结果，存入 data）；`model` 语义不变 |
| `video_gen` | 参数扩展 | `engine` 明确为 `ffmpeg / minimax_h3` 两档主推，`flux / volcano` 保留为高级选项但隐藏在「更多」里；新增 `first_frame_ref`（首帧参考开关） |
| `prompt_en`（新展示态） | **不是独立节点** | 作为 `image_gen.data.prompt_en` 存在，避免画布上多一类节点；翻译是不可见的服务能力，结果在 Composer 里呈现 |

> 为什么不做独立的「翻译节点」：翻译是提示词加工，不是内容产物；做成节点会让画布复杂化且难以和 text 连线语义对齐。放在图片节点内部，符合「一个节点一次产出」的心智。

### 4.2 端口矩阵（保持 V1 逻辑端口归类）

| 源 \ 目标 | `image_gen.in` | `video_gen.in` | `timeline.in` |
| --- | --- | --- | --- |
| `text`（text） | ✅ 提示词来源 | ✅ 提示词补充 | ❌ |
| `image_asset` / `image_gen`（image） | ✅ 参考图 | ✅ 首帧/运镜输入 | ❌ |
| `video_gen` / `video_asset`（video） | ❌ | ❌ | ✅ 片段拼接 |

前端 `isValidConnection` 目前只校验非自连，建议 V2 补上**端口类型校验**（读 `specs` 的 inputs/outputs type，含 `any` 放行），把 V1 Promise 的「前后端双重校验」真正落地，避免用户连出后端 400。

### 4.3 关键参数契约

```jsonc
// image_gen.params（新增/变更用 ★ 标注）
{
  "model": "flux",              // flux | qwen-image2.1
  "translate": "auto",          // ★ auto | off | manual
                                //   auto  = flux 强制英译、qwen 不翻译
                                //   off   = 不翻译（flux 下禁用，因它必须英文）
  "ratio": "9:16", "resolution": "720P"
}
// image_gen.data
{
  "prompt": "雨夜霓虹…",        // 中文原文（用户/上游文本）
  "prompt_en": "Neon-lit…",     // ★ 英译结果，可编辑
  "translated_at": "…",         // ★ 翻译时间，用于缓存失效
  "translate_model": "qwen-vl"  // ★ 记录翻译来源
}

// video_gen.params
{
  "engine": "ffmpeg",           // ffmpeg | minimax_h3（主推）
                                // flux | volcano 收进「更多引擎」
  "motion": "zoom_in",          // ffmpeg 运镜：6 档
  "duration": 5, "ratio": "9:16", "resolution": "480P",
  "first_frame_ref": true,      // ★ ffmpeg 时把上游图片作为首帧
  "cost_confirmed": false       // ★ 付费引擎的显式确认（不入指纹，仅本次 run 用）
}
```

---

## 5. 交互设计详述

### 5.1 中文提示词 → 合格英文提示词（翻译链路）

这是本次最核心的新交互。要点：**翻译可触发、可预览、可编辑、可缓存**。

**触发方式（三选一，优先级从高到低）**
1. 图片节点选 flux 时，Composer 顶部出现提示条：`Flux 需要英文提示词 · 已为你准备翻译` + 按钮「翻译为英文」。生成前若未翻译，点生成时**自动先翻译再生成**（不让用户卡住）。
2. 用户在 Composer 手动点「翻译为英文」。
3. 文本节点右键菜单增加「翻译为英文提示词」（写入 `data.prompt_en`，供下游图片节点消费）。

**展示与编辑**
- 翻译后，Composer 在中文输入框下方展开一个「英文提示词」区块：
  - 显示英文结果，**可编辑**（用户是最终审稿人）；
  - 底部小字：`由 Qwen-VL 翻译 · 点击重新翻译`；
  - 提供「复制英文」「恢复自动翻译」两个小按钮。
- 中英两栏并列时，中文在上（原文）、英文在下（待用），中间一个 `↓ 翻译` 的视觉连接，符合「输入→加工」的阅读顺序。

**「合格提示词」的翻译策略（system prompt 要点）**
不是字面直译，而是扩写成生图模型友好的结构。约定 qwen-vl 的 system prompt 要求输出：
`主体 + 外貌/动作细节 + 环境/背景 + 光线 + 镜头/构图 + 风格质感`，一句话、纯英文、无解释、无引号、≤120 词。
例：`雨夜霓虹街道，赛博朋克，一个撑伞的女人背影，电影感`
→ `A lone woman holding an umbrella from behind, walking on a rain-soaked neon street, cyberpunk cityscape, reflections on wet pavement, cinematic lighting, shallow depth of field, moody atmosphere, photorealistic`

**缓存**：以 `sha256(中文原文 + 翻译策略版本)` 为键，写入 `sv_prompt_translation` 表；命中直接用，避免反复调用 qwen-vl（它也是串行资源）。策略版本变更可批量失效。

### 5.2 图片节点交互

- **模型选择**：Composer 底部模型 chip 显示当前模型。点击展开：`Flux 本地（推荐）` / `Qwen Image 2.1`。flux 带「需英文」小标，qwen 带「支持中文」小标——帮用户理解为什么要翻译。
- **翻译状态联动**：
  - 选 flux + 未翻译 → 显示黄色提示条 + 生成按钮仍可点（内部自动翻译）。
  - 选 qwen → 翻译区块自动收起（保留原文即可），但用户手动翻译过也可切换回来。
- **参考图**：沿用现有 Composer 的 ref tile（上传/资产库/画布选择）。flux 与 qwen 都只取第一张（沿用 `_run_image` 逻辑）。
- **服务互斥提示**：当 flux/qwen 服务另一者正在运行时，生成按钮点下去后状态条显示 `排队中 · 另一生图模型占用中`（由后端信号量/服务锁反馈），避免用户以为卡死。

### 5.3 视频节点交互（ffmpeg / minimaxH3 双轨）

Composer 引擎区改为**双主档 + 更多**的分层，而不是当前把 volcano/flux/ffmpeg 平铺：

```
引擎  [ 🎬 ffmpeg 运镜 · 免费 ]  [ ✨ MiniMax H3 · 付费 ]  [ 更多 ⌄ ]
```

**A. ffmpeg 轨（默认）**
- 参数：运镜（6 档，带小图标）、时长、帧率、比例、分辨率。沿用现有下拉/数字控件。
- 首帧来源：优先上游图片节点的产物；未连图片时按钮置灰并提示「ffmpeg 需要一张图片，请先连接图片节点」。
- 生成按钮文案：`免费生成`。

**B. MiniMax H3 轨（付费，受控）**
- 参数：时长（4–15s）、比例、分辨率（768P / 2K）、提示词（中文原文 + 可选英译）。
- 成本条（Composer 内常驻，选到该引擎即显示）：
  - `预计消耗：≈ X 元（Y 秒 · 768P）` —— 按配置费率表计算，见 §7.1；
  - `今日已用 12.5 / 上限 30 元` + 进度条；
  - 若 KEY 未配置：`未配置 MiniMax Key，请先在 .env 设置 MINIMAX_API_KEY`（按钮禁用，给出指引）。
- 二次确认：点生成弹出确认框，列出 `引擎 / 时长 / 分辨率 / 预估费用 / 今日剩余`，需勾选 `我确认使用付费引擎` 才能提交。
- 异步状态：提交后节点状态依次 `已提交 → 生成中(约需 1–3 分钟) → 完成`，SSE 推送 `provider_status`；显示任务进度文案而非假进度条。
- 失败：错误区显示原因 + 两个操作 `查看任务详情` / `改用 ffmpeg 重做`。

**C. 更多引擎**：`flux 目标帧运镜`（本地免费，画质更丰富）、`火山方舟`（付费，已有 KEY）——收进折叠区，避免干扰主路径。

### 5.4 生成历史与成本账本

- 现有「生成历史」面板（`TopBar.tsx`）的每条 item 增加：`引擎标签`（免费灰 / 付费橙）+ `本次费用`（免费显示 `本地`，付费显示金额）。
- 「积分明细」按钮（当前是 `toast('积分明细暂未接入')`）改为打开**成本账本**抽屉：按画布/按日列出每笔 run 的引擎、时长、费用、状态，可导出 CSV。

### 5.5 全局成本看板（顶栏）

顶栏新增一个成本胶囊：`今日 ¥12.5 / ¥30`，点击展开看板：今日明细、按引擎占比、剩余额度、额度设置入口。免费用户默认看到的是「本地为主，未产生费用」的安心态。

---

## 6. 状态机与数据流

### 6.1 英译（同步，短任务）

```
idle ──触发──▶ translating ──成功──▶ ready(prompt_en 可编辑)
                    └──失败──▶ translate_failed（保留原文，允许重试/手动填写）
```
- 翻译失败**不阻断** qwen 生图；flux 下若翻译失败且用户未手动填英文，才阻断并提示。

### 6.2 图片生成（同步）

沿用 V1：`pending → running → succeeded / failed`，新增 `provider` 记录 `flux / qwen-image`，`output.prompt_en` 记录实际使用的英文，便于追溯。

### 6.3 视频生成（双轨）

```
ffmpeg（同步）:  pending → running → succeeded / failed
minimax（异步）: pending → running(submit) → running(polling, provider_status)
                                          → succeeded / failed
                                          → canceled（预算拦截/用户取消）
```
- 异步 run 靠 `provider_task_id` + `next_poll_at` 续跑，worker 重启不丢任务、不重复提交。
- `fail_stale_runs` 现已排除 `provider_task_id IS NOT NULL` 的行（见 `runs.py`），异步任务不会被误杀——设计要保留这一点。

MiniMax H3 基础对接、数据库字段、非阻塞轮询与重启恢复已经实现，完整契约见 `docs/design.md` 第 8.4 节；本文后续内容只描述成本控制与交互增强增量。

### 6.4 指纹与缓存策略（防重复扣费的关键）

- 现有 `build_fingerprint` 把**上游 run id** 计入指纹：上游重跑会逼下游重跑。对付费视频节点这是危险的（上游图改一次，minimax 就重新付费）。
- V2 调整：
  1. 指纹中的上游标识改用**上游产物的稳定 hash**（`output.assetHash` 或 URL，不含 run id），使「同样产物不触发付费重跑」。
  2. `cost_confirmed` 不入指纹（它是本次授权，不是输入）。
  3. 付费 run 成功后写入结果缓存键 `sha256(节点指纹 + 引擎 + 付费档位)`；同键再次生成直接复用产物并提示「已复用上次结果，未产生新费用」。
- 保留「强制重新生成」（force）入口，但要明确提示「将重新计费」。

---

## 7. 成本控制系统（重点章）

### 7.1 成本模型与费率表（配置化，不写死金额）

在 `app/config.py` 增加可配置费率表（`.env` 或独立 `cost.json`），按引擎 × 分辨率 × 秒计费：

```python
COST_RATES = {
  "ffmpeg":      {"768P": 0.0, "2K": 0.0},        # 本地，零成本
  "flux":        {"768P": 0.0, "2K": 0.0},        # 本地，零成本
  "volcano":     {"480P": 0.12, "720P": 0.25, "1080P": 0.5},  # 示例，以官方为准
  "minimax_h3":  {"768P": 0.30, "2K": 0.60},      # 示例，以官方为准（元/秒）
}
DAILY_BUDGET_YUAN = float(os.environ.get("DAILY_BUDGET_YUAN", "30"))
PER_RUN_LIMIT_YUAN = float(os.environ.get("PER_RUN_LIMIT_YUAN", "10"))
```

> 具体单价由运营/用户按官方价格填写，设计只定义 `estimate_cost(engine, resolution, duration)` 这个函数契约与展示位置。

### 7.2 五道闸门（从交互到后端层层拦截）

| 闸门 | 位置 | 作用 |
| --- | --- | --- |
| G1 默认免费 | 节点默认值 / UI | 生图默认 flux、视频默认 ffmpeg；付费引擎必须显式切换 |
| G2 成本预估 | Composer 成本条 | 切换付费引擎即显示 `预计消耗`，用户随时看到 |
| G3 二次确认 | 生成确认框 | 勾选确认 + 显示剩余额度，防误触 |
| G4 预算校验 | 后端 `create_single_run` | 校验 `本次预估 ≤ 单次上限`、`今日累计 + 本次 ≤ 日上限`，超限返回 409 `BUDGET_EXCEEDED`，附当前累计与上限 |
| G5 账本审计 | `sv_cost_ledger` | 每次付费 run 记账（预估/实际/状态），可查可对账 |

### 7.3 账本与额度

新增表 `sv_cost_ledger`：

```sql
CREATE TABLE sv_cost_ledger (
  id BIGSERIAL PRIMARY KEY,
  graph_id BIGINT REFERENCES sv_graph(id) ON DELETE SET NULL,
  run_id BIGINT REFERENCES sv_node_run(id) ON DELETE SET NULL,
  node_id TEXT,
  engine TEXT NOT NULL,
  resolution TEXT, duration_seconds NUMERIC(6,2),
  estimate_yuan NUMERIC(10,4), actual_yuan NUMERIC(10,4),  -- 实际费用（若 API 返回）
  status TEXT NOT NULL DEFAULT 'pending',  -- pending/charged/failed/refunded/free
  provider_task_id TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ON sv_cost_ledger (created_at) WHERE status = 'charged';
```

- 提交付费 run 时写 `pending` 账目；成功/失败回调更新 `charged/failed`。
- 今日累计 = `SUM(actual_yuan or estimate_yuan) WHERE created_at >= today AND status IN ('pending','charged')`。
- 额度设置在成本看板里改，写入 `.env` 或 `sv_user_settings`（单用户场景先放配置）。

### 7.4 失败 / 重试不重复扣费

1. minimax 提交前先查 `sv_cost_ledger` 是否已有同 `provider_task_id` 的 `pending` 记录 → 有则只轮询不重新提交。
2. worker 轮询到 `success` 才计费；`failed` 不计费（或按官方实际结算更新）。
3. 重试按钮：若原 run 有 `provider_task_id`，走「续查任务」而非「新建任务」。
4. 结果缓存命中不写新账目。

### 7.5 「先预览后付费」的产品化建议（可选增强）

在视频节点提供一个「**先做免费预览**」按钮：用上游图 + flux/ffmpeg 快速出 2s 低清运镜，用户确认构图/运镜方向满意后，再点「用 MiniMax H3 出正式版」。用几乎零成本的预览避免高价生成废片——这是最符合「严格控制成本」的交互设计。

---

## 8. API 契约变更（增量）

| 方法 | 路径 | 变更 | 说明 |
| --- | --- | --- | --- |
| POST | `/api/translate` | 新增 | `{text, target:'en', strategy:'image_prompt'}` → `{prompt_en, cached, elapsed_ms}`；调 qwen-vl 50021 |
| GET | `/api/cost/estimate` | 新增 | `?engine=minimax_h3&resolution=768P&duration=5` → `{estimate_yuan, daily_used, daily_limit, per_run_limit}` |
| GET | `/api/cost/ledger` | 新增 | `?from&to&graph_id` → 账本明细 + 汇总，支持 CSV |
| GET | `/api/cost/summary` | 新增 | `{today_used, daily_limit, by_engine:{...}}` 给顶栏胶囊 |
| POST | `/api/graphs/{id}/nodes/{node_id}/run` | 扩展 | body 增 `cost_confirmed?: boolean`；付费引擎未确认或超预算返回 409 `BUDGET_EXCEEDED` / 428 `COST_CONFIRM_REQUIRED` |
| GET | `/api/graphs/{id}/events` | 扩展 | SSE 帧 `provider_status`/`provider_task_id` 已序列化，前端补渲染 |

错误码新增：`COST_CONFIRM_REQUIRED`(428)、`BUDGET_EXCEEDED`(409)、`MINIMAX_KEY_MISSING`(422)、`TRANSLATE_FAILED`(502)。

---

## 9. 后端改造清单（文件级）

| 文件 | 改动 |
| --- | --- |
| `app/services/providers/text_translate.py`（新） | 调 `50021/v1/chat/completions`（OpenAI 兼容，model 必填 `mlx-community/Qwen3-VL-4B-Instruct-4bit`）；system prompt 按 §5.1；解析 `choices[0].message.content`；超时/降级 |
| `app/services/translation_cache.py`（新） | hash→英文 的查/写/失效；落 `sv_prompt_translation` |
| `app/services/providers/image_flux.py` | 生成前确保拿到英文：若 `prompt_en` 存在用它，否则调翻译；记录实际 prompt |
| `app/services/executor.py` | MiniMax 的 `submit_minimax_run/query_minimax_run/complete_minimax_run` 已实现；后续仅需 `_run_image` 传 `prompt_en` 给 flux，以及结果缓存与账本写入 |
| `app/workers/node_worker.py` | `due_provider_runs()` 非阻塞轮询、成功下载上传与失败回写已实现，等待阶段不占并发组；后续仅补成本账本状态 |
| `app/services/cost.py`（新） | `estimate_cost()`、`check_budget()`、`charge()`、`today_used()` |
| `app/api/cost.py`（新） | §8 的 4 个成本接口 |
| `app/api/translate.py`（新） | `/api/translate` |
| `app/config.py` | 新增 `COST_RATES`、`DAILY_BUDGET_YUAN`、`PER_RUN_LIMIT_YUAN`、`VLM_API_BASE(50021)`、`VLM_MODEL` |
| `sql/schema.sql` | 新增 `sv_prompt_translation`、`sv_cost_ledger` |
| `app/services/node_specs.py` | `video_gen.engine` UI 顺序调整（主推两档），`image_gen` 增 `translate` 参数 |

---

## 10. 前端改造清单（文件级）

| 文件 | 改动 |
| --- | --- |
| `editor/src/components/MediaComposer.tsx` | ① 英译区块（中英对照、可编辑、重新翻译）；② 引擎双主档 + 更多；③ 成本条 + 确认框；④ 异步状态文案；⑤ 引擎选项从后端 specs 读（去掉写死的 `['volcano','flux','ffmpeg']`，否则 minimax 永远出不来） |
| `editor/src/store/editorStore.ts` | 新增 `translatePrompt()`、`loadCostSummary()`、`confirmCost()`；`data.prompt_en` 读写；`isValidConnection` 补端口类型校验 |
| `editor/src/components/TopBar.tsx` | 顶栏成本胶囊 + 成本账本抽屉（替换「积分明细暂未接入」toast） |
| `editor/src/lib/api.ts` / `types.ts` | 新增 translate/cost 接口与类型 |
| `editor/src/components/AiChatDrawer.tsx` | V2 可先不动（当前为静态演示）；后续把「与 AI 对话」产出写入节点的 prompt/prompt_en |

---

## 11. 分期与验收

| 阶段 | 内容 | 验收标准 |
| --- | --- | --- |
| **P0 翻译链路** | qwen-vl provider + 缓存 + Composer 英译区块 + flux 走英文 | 输入中文→翻译出合格英文→flux 成功出图（不再报 CJK 错误）；qwen 仍可用中文出图 |
| **P1 视频双轨** | ffmpeg 默认轨 + minimax 执行器/轮询接线 + 前端引擎分层 | 选 ffmpeg 出运镜视频；选 minimax_h3 真正走异步提交+轮询出视频，worker 重启可续 |
| **P2 成本控制** | 费率表/预估/确认/预算校验/账本/看板 | 超预算被 409 拦截；每次付费有账目；今日累计准确；失败不重复扣费 |
| **P3 体验增强** | 结果缓存、先预览后付费、更多引擎收纳、端口校验 | 同参数重生成提示「已复用未扣费」；免费预览链路可用 |

---

## 12. 风险与待定

1. **minimax 定价与 KEY**：`MINIMAX_API_KEY` 需用户在项目 `.env` 中按官方密钥配置；费率表金额请按实时价格核对，本文示例数字不可直接上线。
2. **qwen-vl 翻译质量**：4B 模型扩写能力有限，system prompt 需实测调优；必要时把「润色」与「翻译」拆成两次调用。
3. **服务互斥**：flux/qwen 自动拉起与共享锁要对齐，避免 A 运行时 B 被 `ensure_service` 强行拉起；建议 provider 侧先查 `.image-service.active`。
4. **异步轮询占用并发组**：minimax 轮询阶段不应长期占 `video` 并发槽（2 个），否则阻塞 ffmpeg；建议轮询独立调度、不占信号量。
5. **上游指纹改动的影响面**：把 run id 换成产物 hash 会影响整图跳过逻辑，需回归 V1 的 M4 验收。
6. **多用户/公网**：当前单用户本地运行；若上公网，成本闸门必须升级为服务端强制（前端确认不可信）。

---

> 下一步：请确认 §4.3 参数契约、§7 成本闸门与 §11 分期顺序。确认后即可按 P0 → P3 开工。
