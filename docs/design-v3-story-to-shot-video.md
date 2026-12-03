# V3 故事 → 分镜 → 角色/场景 → 配音 → 开口说话成片 流水线设计

> 状态：设计稿，待确认后开工
> 适用项目：`~/PycharmProjects/ai-short-video`（FastAPI 后端 + `editor/` React 画布 + worker 队列）
> 上游文档：`docs/design.md`（画布骨架）、`docs/design-v2-image-video.md`（图文视频链路与成本控制）
> 本文目标：把「一段笑话小故事 → 剧本 → 分镜/角色 → 角色图/场景图 → 配音 → 融合图 → 唇同步说话 → 缝合背景成片」整条自动流水线，落到可开发的节点、数据契约、本地工具封装和提示词粒度。

---

## 1. 目标与一句话流程

### 1.1 产品目标

用户输入一段笑话/小故事，系统自动产出一条带角色对话、人物与场景融合、人物开口说话的短视频：

```
原始小故事
  → ① 剧本扩写（火山方舟 LLM）
  → ② 拆分镜 + 提取角色（LLM 输出结构化 JSON）
  → ③ 角色立绘生成（flux，与场景分开画，保证人物一致）
  → ④ 无人物场景图生成（flux，独立底图）
  → ⑤ CosyVoice 配音（按角色音色），ffprobe 量出每句音频时长
  → ⑥ 人物+场景融合图（flux 图生图：角色立绘 + 场景图作参考，≤4 张）
  → ⑦ 抠图取人头（rembg / BiRefNet，待安装）
  → ⑧ 唇同步说话视频（MuseTalk-MLX 主，FasterLivePortrait 备）
  → ⑨ 说话视频缝回背景 + 运镜/多图拼接 + 混音（ffmpeg）→ 成片
```

### 1.2 核心设计原则

1. **复用现有骨架，不重写**：现有 `graph + node_specs + executor + worker + providers + sv_node_run` 已具备 DAG 编排、脏节点指纹、分组并发、断点续跑、SSE 回流。本方案只**新增节点类型与 provider**，不改画布交互骨架。
2. **重模型全部留在 `~/tools`，独立 conda 环境**；工程内只放**薄封装 CLI / HTTP 调用**，不把重型依赖写进后端 `.venv`。
3. **人物一致性靠「先角色卡、后融合」**：角色立绘与场景图分开生成；融合阶段把角色立绘作为图生图参考图喂给 flux，而不是让 flux 每次重新想象人物。
4. **对话时长驱动分镜时长**：先出 TTS 音频，用 ffprobe 取真实时长，再决定场景图/说话片段长度、是否运镜、是否需要多图拼接；而不是先拍脑袋定 5 秒。
5. **开口说话一定带背景**：唇同步只驱动「人头」，产出透明/抠像人头视频，再用 ffmpeg overlay 缝回融合场景底图，杜绝无背景悬浮人头。

### 1.3 非目标（本期不做）

- 不做多角色同框对话的口型交替调度（V3 先做单角色单镜头；同框靠融合图静态呈现）。
- 不做云端数字人服务；唇同步一律走本机 MLX。
- 不做时间轴多轨精剪（仍归 video-cutter）；本流水线只产出可串联的镜头片段与一条成片。

---

## 2. 现状盘点（基于代码事实）

### 2.1 已具备 ✅

| 能力 | 位置 | 说明 |
| --- | --- | --- |
| DAG 画布 / 拓扑排序 / 脏节点指纹 | `app/services/graph.py` | 新增节点类型只需在 `node_specs.py` 注册 |
| 节点执行器 / provider 分发 | `app/services/executor.py` | `execute_run()` 按 `node_type` 分发，新增分支即可 |
| 队列 / 分组并发 / 断点续跑 / SSE | `app/services/queue.py`、`workers/node_worker.py` | 并发分组在 `config.NODE_CONCURRENCY` |
| flux 生图 provider | `app/services/providers/image_flux.py` | 已支持多参考图；提示词先英译 |
| flux 服务自拉起 | `providers/video_flux.py::ensure_service` | 端口探测 + 等待就绪的模式可复用到 TTS/唇同步 |
| ffmpeg 运镜 / 形变 / 拼接 | `providers/video_ffmpeg.py` | `generate / morph / concat` 已就绪 |
| 火山方舟调用 | `providers/text_ark.py` | OpenAI 兼容 Chat Completions，可复用其 key 与 base url |
| 素材落盘与探测 | `services/storage.py` | `upload_file / probe_media` 已返回宽高时长 |
| 本地模型与 conda 环境 | `~/tools`、`~/PycharmProjects` | 见下表 |

### 2.2 本地模型与环境实测对照

| 能力 | 代码/目录 | conda 环境 | 端口/入口 | 状态 |
| --- | --- | --- | --- | --- |
| 图片/帧生成 flux | `~/tools/Flux2Klein` | `flux2` | HTTP `127.0.0.1:8000` | ✅ 已在工程内对接 |
| TTS 配音 | `~/tools/CosyVoice` | `cosyvoice` | API `127.0.0.1:50001`（webui 50000） | ✅ 已安装，**后端尚未接 provider** |
| 唇同步（主） | `~/tools/musetalk-mlx`（weights-mlx 已就位） | `musetalk-mlx` | CLI / 本地脚本 | ✅ 已安装，**后端尚未接 provider** |
| 唇同步（备） | `~/PycharmProjects/FasterLivePortrait-MLX`（`api.py`） | `fasterliveportrait-mlx` | 本地 API/脚本 | ✅ 环境已建，源码在 PycharmProjects |
| 抠图 / 人头分割 | — | 待建 | — | ❌ **需安装到 `~/tools`（见 §10）** |
| 音频特征 / 人脸检测 | Whisper、人脸检测器 | 复用对应 env | 可选辅助 | ⚠️ 按需 |
| 合成 | ffmpeg | 系统 `/Users/liuquan/.local/bin/ffmpeg` | — | ✅ |

### 2.3 关键缺口 ❌

1. 没有「剧本 → 分镜 → 角色」的结构化文本节点（现有只有裸 `text`）。
2. 没有 TTS provider、抠图 provider、唇同步 provider、融合图 provider。
3. 没有「以音频时长反推镜头时长」的元数据流转。
4. 没有把唇同步人头视频**缝回背景**的合成环节。
5. 抠图工具尚未安装。

---

## 3. 端到端流水线（阶段与 DAG）

### 3.1 阶段划分

| 阶段 | 节点类型（拟） | 输入 | 输出 | 重模型 |
| --- | --- | --- | --- | --- |
| 0 文本入口 | `text`（已有） | 用户原始小故事 | 原文 | — |
| 1 剧本扩写 | `script_expand` | 原文 | 剧本正文（含角色名、对白、场景标注） | 方舟 LLM |
| 2 拆分镜/提角色 | `storyboard_parse` | 剧本正文 | `characters[]` + `shots[]` 结构化 JSON | 方舟 LLM |
| 3 角色立绘 | `char_ref_gen` | 角色卡 | 每个角色 1 张立绘（正面半身） | flux |
| 4 场景底图 | `scene_bg_gen` | 分镜场景描述 | 每个镜头 1 张**无人物**场景图 | flux |
| 5 配音 | `tts_cosyvoice` | 角色台词 + 角色音色 | 每句一条音频 + 时长 | CosyVoice |
| 6 融合成图 | `fusion_image` | 角色立绘 + 场景底图 + 画面描述 | 人物+场景融合图 | flux 图生图 |
| 7 抠图取人头 | `matting_face` | 融合图 | 人头/半身抠像 PNG（带 alpha）+ 人脸框 | rembg/BiRefNet |
| 8 唇同步 | `lip_sync` | 抠像人头 + 对应音频 | 开口说话视频（人头层，透明/绿幕底） | MuseTalk-MLX / FLP |
| 9 缝合成片 | `compose_shot` | 融合底图 + 说话人头视频 + 音频 | 单镜头成片 mp4 | ffmpeg |
| 10 汇总 | `timeline`（已有） | 各镜头成片 | 整条视频 | ffmpeg concat |

### 3.2 节点依赖关系（单镜头视角）

```
text(原文)
  └─ script_expand ──▶ storyboard_parse ──┬─▶ char_ref_gen(角色卡 → 立绘)
                                          ├─▶ scene_bg_gen(场景描述 → 无人物底图)
                                          └─▶ tts_cosyvoice(台词 → 音频 + 时长)
                                                  │
            char_ref ──┐                           │
            scene_bg ──┴─▶ fusion_image ──▶ matting_face ──▶ lip_sync ──▶ compose_shot ──▶ timeline
                                              ▲                  ▲              ▲
                                              └─ 人脸框          └─ 音频        └─ 底图 + 音频 + 时长
```

> 说明：`char_ref_gen` / `scene_bg_gen` / `tts_cosyvoice` 三者互不依赖，可并行；`fusion_image` 必须等角色立绘和场景底图都就绪；`lip_sync` 必须等抠像人头和音频都就绪。

### 3.3 一个分镜（shot）的完整生命周期字段

流水线以「镜头」为最小可重跑单元。任一上游变化，只重跑受影响镜头（复用现有脏节点指纹机制）。

---

## 4. 数据契约（结构化 JSON）

结构化结果存 `sv_node_run.output`（JSONB），与现有 `output` 字段兼容；新增的复杂结构不另建表，首期直接放 JSONB，后续再拆表。

### 4.1 角色 `Character`

```json
{
  "char_id": "c1",
  "name": "老王",
  "age": "中年",
  "appearance": "微胖，秃顶，戴老花镜，穿灰夹克",
  "personality": "小气又爱面子",
  "speaking_style": "语速慢，爱打官腔，口头禅'不是我说'",
  "voice": {
    "gender": "male",
    "pitch": "low",
    "speed": 0.95,
    "reference_audio": "asset://clone.wav",
    "voice_id": "char_c1"
  },
  "ref_image_url": "asset://.../char_c1.png",
  "prompts": {
    "portrait": "..., flux 角色立绘提示词（英文）",
    "fusion": "..., 融合时复用的人物外观描述"
  }
}
```

### 4.2 分镜 `Shot`

```json
{
  "shot_id": "s3",
  "index": 3,
  "characters": ["c1"],
  "scene_desc": "清晨包子铺门口，蒸笼冒着白汽，街边路灯还亮着",
  "scene_image_url": "asset://.../scene_s3.png",
  "line": {
    "speaker": "c1",
    "text": "不是我说，这包子它就不是这个价！",
    "audio_url": "asset://.../line_s3.wav",
    "duration_sec": 4.62
  },
  "camera": {
    "motion": "push_in",
    "need_multi_image": false,
    "note": "台词短，单图缓推即可"
  },
  "fusion_image_url": "asset://.../fusion_s3.png",
  "face_crop": { "matte_url": "asset://.../face_s3.png", "bbox": [x, y, w, h] },
  "talking_video_url": "asset://.../talk_s3.mp4",
  "clip_video_url": "asset://.../clip_s3.mp4"
}
```

### 4.3 流水线汇总 `Storyboard`

```json
{
  "title": "包子铺砍价记",
  "genre": "搞笑段子",
  "characters": [ /* Character[] */ ],
  "shots": [ /* Shot[] */ ],
  "global_style": "3D 卡通皮克斯风，暖色调，9:16 竖屏",
  "canvas": { "ratio": "9:16", "resolution": "720P" }
}
```

### 4.4 镜头时长与运镜决策规则（由 `storyboard_parse` + TTS 时长共同决定）

| 条件 | 镜头时长 | 运镜 | 拼接策略 |
| --- | --- | --- | --- |
| 台词音频 ≤ 3s | 取音频时长 + 0.3s 尾留白 | 轻微 push_in 或静止 | 单张融合图 |
| 台词音频 3–8s | 取音频时长 | 缓推 / 横移 | 单图 + 运镜 |
| 台词音频 > 8s 或场景描述含明显动作 | 音频时长切分为 2 段 | 两段之间 crossfade | 同场景生成 2 张变体图拼接 |
| 无台词纯过渡镜头 | 1.5–2.5s | zoom_out / pan | 单图运镜 |

> 时长以 **ffprobe 实测音频时长**为准；上表阈值写进配置，可在节点参数里调。

---

## 5. 目录与模块划分

### 5.1 代码落点（工程内，独立模块）

```
~/PycharmProjects/ai-short-video/
├── app/
│   ├── services/
│   │   ├── providers/                 # 已有：对外能力薄封装
│   │   │   ├── text_ark.py            # 已有：方舟 Chat（扩写/拆分镜复用）
│   │   │   ├── image_flux.py          # 已有：生图/图生图
│   │   │   ├── tts_cosyvoice.py       # 新增：调 50001 TTS
│   │   │   ├── matting_rembg.py       # 新增：抠图/人头分割
│   │   │   ├── lip_musetalk.py        # 新增：MuseTalk-MLX 唇同步（主）
│   │   │   ├── lip_flp.py             # 新增：FasterLivePortrait（备）
│   │   │   └── video_ffmpeg.py        # 已有：overlay 缝合/concat/运镜
│   │   ├── pipeline/                  # 新增：流水线领域逻辑（不碰 HTTP）
│   │   │   ├── contracts.py           # Character/Shot/Storyboard 模型与校验
│   │   │   ├── duration.py            # 音频时长 → 镜头时长/运镜决策
│   │   │   ├── fusion_refs.py         # 组装 flux ≤4 张参考图
│   │   │   └── prompts.py             # 各步提示词模板（见 §8）
│   │   ├── node_specs.py              # 改：注册新节点类型
│   │   └── executor.py                # 改：新增节点分发分支
│   └── workers/node_worker.py         # 复用：无需改结构
├── toolcli/                           # 新增：本地重模型命令行封装（工程内独立目录）
│   ├── README.md                      # 每个工具的调用协议、环境、健康检查
│   ├── cosyvoice/tts.sh
│   ├── matting/segment.sh
│   ├── lip/musetalk.sh
│   ├── lip/flp.sh
│   └── common.sh                      # 环境激活、超时、JSON 入参/出参约定
└── docs/design-v3-story-to-shot-video.md
```

### 5.2 工具环境映射（重模型不进后端 `.venv`）

| 封装脚本 | 工作目录 | conda env | 调用方式 |
| --- | --- | --- | --- |
| `toolcli/cosyvoice/tts.sh` | `~/tools/CosyVoice` | `cosyvoice` | 优先 HTTP `127.0.0.1:50001`；未起则脚本内 `start.sh api` 拉起 |
| `toolcli/matting/segment.sh` | `~/tools/matting`（待建） | `matting`（待建） | 子进程调 rembg/BiRefNet |
| `toolcli/lip/musetalk.sh` | `~/tools/musetalk-mlx` | `musetalk-mlx` | 子进程调推理脚本，输入 图+音频，输出说话视频 |
| `toolcli/lip/flp.sh` | `~/PycharmProjects/FasterLivePortrait-MLX` | `fasterliveportrait-mlx` | 子进程 / 本地 API |
| flux | `~/tools/Flux2Klein` | `flux2` | 已有 HTTP 8000 |

### 5.3 CLI 封装统一协议（关键约定）

每个 `toolcli/**/*.sh` 遵守同一契约，后端 provider 只认这个契约，不感知内部是 HTTP 还是子进程：

- **入参**：stdin 传一个 JSON（或 `--input file.json`），字段见各工具。
- **出参**：stdout 只输出一个结果 JSON；日志全部走 stderr。
- **出参 JSON**：
  ```json
  { "ok": true, "outputs": { "audio_path": "...", "duration_sec": 4.62 }, "meta": { "model": "cosyvoice3" } }
  ```
  失败时 `{ "ok": false, "error": "..." }`，退出码非 0。
- **环境**：脚本内部 `source`/激活对应 conda env；后端 `.venv` 不安装这些重依赖。
- **健康检查**：脚本支持 `health` 子命令，返回 0/1；provider 侧复用现有 `ensure_service()` 模式先探活再调用。
- **超时**：由 `config` 统一控制；唇同步/TTS 给长超时，抠图给短超时。

### 5.4 并发与内存互斥（沿用现有分组思路）

在 `config.NODE_CONCURRENCY` 新增分组：

| 分组 | 上限 | 说明 |
| --- | --- | --- |
| `local_image`（已有） | 1 | flux 独占内存，角色图/场景图/融合图串行 |
| `tts` | 1 | CosyVoice 串行 |
| `lip_sync` | 1 | 唇同步 MLX 独占，MuseTalk 与 FLP 不并行 |
| `matting` | 1 | 抠图轻量，但与唇同步错峰 |
| `ffmpeg`（已有） | 1 | 缝合/拼接 |

> flux 与唇同步是否互斥按实测内存定；24G 内存下建议 `local_image` 与 `lip_sync` 不同时跑满，在 worker 调度层加跨组互斥锁（首期可简单串行化）。

---

## 6. 各步骤详细设计

### 6.1 剧本扩写 `script_expand`

- **输入**：原文 `text`；参数：`genre`（默认搞笑段子）、`target_len`。
- **做什么**：调用方舟 Chat Completions（复用 `text_ark` 的 key/base url，独立 client），把小故事扩成可拍剧本：保留笑点与冲突，补全对白、情绪、动作；场景仍用占位符标注，便于下一步拆分镜。
- **输出**：剧本正文纯文本（写入 `output.text`）。
- **失败处理**：LLM 超时/JSON 失败重试 2 次；仍失败把原文透传进下一步，不阻断。
- **提示词**：见 §8.1。

### 6.2 拆分镜 + 提取角色 `storyboard_parse`

- **输入**：剧本正文。
- **做什么**：LLM 强制返回 JSON（`response_format=json_object`，参考 ai-writer `chat_json` 的解析兜底），抽出 `characters[]` 与 `shots[]`；每个 shot 含场景描述、说话人、台词、情绪、建议运镜。
- **输出**：`Storyboard` 初稿（角色暂无立绘、镜头暂无素材 URL）。
- **校验**：后端用 `contracts.py` 做 schema 校验；缺字段时回退让 LLM 重修一次。
- **提示词**：见 §8.2。

### 6.3 角色立绘生成 `char_ref_gen`（保证人物一致的第一张图）

- **输入**：单个 `Character`。
- **做什么**：用角色外观/性格/画风拼角色立绘提示词，flux 生成**正面半身参考立绘**（3:4 竖幅，锁脸与发型服装）。每个角色只生成一次，后续融合图复用这张。
- **输出**：`ref_image_url` 回写角色卡。
- **一致性要点**：提示词固定「同一角色、正面、中性表情、纯色/简单背景、全身服装可见」；不要在这一步画场景。
- **提示词**：见 §8.3。

### 6.4 无人物场景底图 `scene_bg_gen`

- **输入**：shot 的 `scene_desc` + 全局画风。
- **做什么**：flux 生成**无人物**场景底图（明确 negative：no people, no character, empty scene）。这是后续融合的背景层。
- **输出**：`scene_image_url`。
- **尺寸**：按成片比例（默认 9:16），尺寸白名单复用 `executor.IMAGE_SIZES`。

### 6.5 CosyVoice 配音 `tts_cosyvoice`

- **输入**：台词文本、角色音色参数（`voice`）。
- **做什么**：调 CosyVoice API（50001）按角色合成；支持参考音色克隆（`reference_audio`）。产出 wav/mp3 后用 ffprobe 取 `duration_sec`。
- **输出**：`audio_url` + `duration_sec` + 音色标识。
- **时长回流**：时长写回 shot，供 §4.4 决策镜头长度与运镜。
- **健壮性**：某角色合成失败，先用默认音色兜底并标记 `voice_fallback=true`，不让整条流水线中断。
- **封装**：`toolcli/cosyvoice/tts.sh`，环境 `cosyvoice`。

### 6.6 人物+场景融合图 `fusion_image`（flux 图生图，≤4 参考图）

- **输入**：角色立绘（1 张）、场景底图（1 张）、画面/构图描述。
- **做什么**：flux 图生图，把人物按描述摆进场景；参考图数量严格 ≤4（见 §7.3）。提示词描述人物在场景中的位置、姿态、景别、光线。
- **输出**：`fusion_image_url`（人物+场景合一的最终底图）。
- **一致性要点**：角色立绘作为第一参考图，提示词要求「保持参考图 1 中人物的脸、发型、服装不变」。
- **封装**：复用 `image_flux.generate(..., ref_paths=[...])`，在 `pipeline/fusion_refs.py` 里组装参考图顺序。

### 6.7 抠图取人头 `matting_face`

- **输入**：融合图。
- **做什么**：
  1. 人像/前景分割：rembg（`isnet-anime` 动漫向 / `BiRefNet` 写实向，按画风选模型）得到带 alpha 的人物层。
  2. 人脸检测：在人物层上定位人脸框，裁剪出**头+肩**区域（唇同步需要稳定的头部构图），输出抠像人头 PNG + `bbox`。
- **输出**：`matte_url`（人头抠像，透明底）、`bbox`、原始人物层路径。
- **说明**：这一步是为了让唇同步只作用于头部；身体/背景在 §6.9 由底图承担。
- **封装**：`toolcli/matting/segment.sh`，环境 `matting`（待建，见 §10）。

### 6.8 唇同步说话视频 `lip_sync`

- **输入**：抠像人头 PNG、对应台词音频、人脸框。
- **主引擎 MuseTalk-MLX**：以人头图 + 音频驱动口型，输出头部说话视频（保留透明底或纯色幕，便于后续键控）。
- **备引擎 FasterLivePortrait**：MuseTalk 失败/人脸不可用时切换；在节点参数里可强制选择。
- **输出**：`talking_video_url`（人头层视频，时长与音频对齐）。
- **对齐**：视频时长以音频时长为准；fps/分辨率与底图一致。
- **封装**：`toolcli/lip/musetalk.sh`（env `musetalk-mlx`）、`toolcli/lip/flp.sh`（env `fasterliveportrait-mlx`）。

### 6.9 缝合背景 + 运镜 + 合成单镜头 `compose_shot`

- **输入**：融合底图、说话人头视频（含 alpha/幕布）、音频、镜头时长、运镜参数、人脸框。
- **做什么**（ffmpeg 滤镜链）：
  1. 底图按目标比例/分辨率标准化；需要运镜时复用 `video_ffmpeg.build_filter`。
  2. 人头视频去背（alpha 直通或色幕键控 `colorkey`），按 §6.7 的 `bbox` 对齐回底图原人脸位置，`overlay` 贴回。
  3. 混入台词音频；时长对齐音频 + 尾留白。
  4. 输出单镜头成片 `clip_video_url`。
- **多图拼接**：当 §4.4 判定需要两张场景变体时，先生成变体融合图，两段说话/运镜片段用 `xfade` 拼接（复用 `morph` 思路）。
- **输出**：单镜头 mp4，回写 shot。
- **汇总**：所有镜头进现有 `timeline` 节点 `concat` 成整条成片，可挂全局 BGM（后续）。

---

## 7. 关键技术决策与约束

### 7.1 人物一致性：双图分离策略

- **角色立绘**独立生成、独立复用，不掺场景；**场景底图**明确无人。
- 融合阶段才把二者合到一起，flux 图生图以立绘为参考锁脸/锁服装。
- 同一角色在不同镜头复用**同一张立绘**作为参考图，避免每张图重新想象长相。

### 7.2 对话时长驱动镜头长度

- 顺序固定为：**先 TTS 出音频 → ffprobe 量时长 → 再定镜头时长/运镜/是否拼接**。
- 不允许先定视频时长再硬塞音频；口型与画面必须以音频时长为基准对齐。

### 7.3 flux 参考图 ≤4 张的分配

| 用途 | 参考图 | 数量 |
| --- | --- | --- |
| 角色立绘生成 | 无（文生图） | 0 |
| 场景底图生成 | 无（文生图） | 0 |
| 融合图 | 角色立绘 + 场景底图（+ 可选上一镜头构图参考） | 2–3，留 1 张余量 |
| 变体/重绘 | 上一版融合图 + 角色立绘 | ≤2 |

> 超过 4 张时在 `fusion_refs.py` 里做优先级裁剪：角色立绘 > 场景底图 > 历史构图。

### 7.4 开口说话必须带背景

- 唇同步产物只是「人头层」，不直接当成片。
- 人头层通过 overlay 缝回融合底图的原人脸位置；背景、身体、环境始终来自底图，保证「在某个场景里说话」而非悬浮头像。

### 7.5 提示词语言

- flux 相关提示词走英文（复用 `text_ark.translate_with_fallback`）；LLM 剧本/拆分镜用中文；TTS 文本用中文。

### 7.6 失败与降级矩阵

| 环节 | 失败降级 |
| --- | --- |
| LLM 扩写 | 原文透传 |
| LLM 拆分镜 | 重修一次；仍失败则按台词行粗切分镜 |
| 角色/场景生图 | 重试 1 次；失败镜头标记缺图，融合时退化为纯场景 |
| TTS | 默认音色兜底 |
| 抠图 | 失败则整图进唇同步（不裁剪人头），并告警 |
| 唇同步 | MuseTalk → FLP 切换；都失败则退化为底图 + 运镜 + 音频的静态说话镜头 |
| 缝合 | ffmpeg 报错保留中间产物，便于排查 |

---

## 8. 提示词库（集中放 `app/services/pipeline/prompts.py`）

> 约定：LLM 结构化节点一律要求**纯 JSON、无 markdown 包裹**；解析兜底沿用 ai-writer `chat_json` 的去代码块/取首尾花括号逻辑。

### 8.1 剧本扩写 `script_expand`

**System**

```
你是一名短视频搞笑段子编剧。把用户给的小故事扩写成可拍摄的剧本。
要求：
1. 保留原故事的核心笑点、冲突和反转，不改变结局。
2. 补全人物对白、语气、情绪、微动作；对白口语化，避免书面腔。
3. 场景用独占一行的占位符标注：# {[S1][一句话场景描述]}，按顺序编号。
4. 每次角色开口前用「角色名：」开头，例：老王：不是我说……
5. 只输出剧本正文，不要标题、解释、JSON 或前后缀。
```

**User**

```
【原始小故事】
{raw_story}

【类型】{genre}
【目标篇幅】约 {target_len} 字

请按编剧规约扩写为剧本。
```

### 8.2 拆分镜 + 提角色 `storyboard_parse`

**System**

```
你是短视频分镜导演。把剧本拆解为结构化 JSON，供后续生图、配音、唇同步使用。
必须输出纯 JSON（不要 markdown 代码块），结构如下：
{
  "title": "一句话标题",
  "genre": "题材",
  "global_style": "统一美术风格（含画风、色调、画幅氛围）",
  "characters": [
    {
      "char_id": "c1",
      "name": "名字",
      "age": "年龄段",
      "appearance": "外貌：体型、发型、五官、标志性穿着，一句话",
      "personality": "性格一句话",
      "speaking_style": "语速/口音/口头禅/说话节奏",
      "voice": {"gender": "male|female", "pitch": "low|mid|high", "speed": 0.8~1.2}
    }
  ],
  "shots": [
    {
      "shot_id": "s1",
      "index": 1,
      "characters": ["c1"],
      "scene_desc": "无人物的场景环境描述：地点、时间、光线、关键物件",
      "speaker": "c1 或 null（无台词）",
      "line": "台词原文，无台词为 null",
      "emotion": "说话时情绪",
      "camera": "push_in|pull_out|pan_left|pan_right|static",
      "need_multi_image": true|false
    }
  ]
}
规则：
- 一个镜头只讲一个动作/一句核心台词；台词过长可拆成多个镜头。
- scene_desc 里不要出现人物长相，人物信息只放 characters。
- camera 为建议值；need_multi_image 在动作大或台词长时为 true。
- char_id 在 shots.characters / shots.speaker 中必须能在 characters 里找到。
```

**User**

```
【剧本正文】
{script_text}

请拆解为 characters 与 shots，输出纯 JSON。
```

### 8.3 角色立绘提示词（flux，内部先英译）

**中文草稿 → 英译后喂 flux**

```
角色立绘参考图：{appearance}，性格{personality}，{global_style}。
正面半身，中性表情，站姿端正，五官清晰，发型与服装完整可见，
纯色简洁背景，无场景道具，无文字，高质量角色设定图，光线均匀。
Negative: 场景, 多人, 侧脸, 夸张表情, 文字, 水印, 模糊, 低分辨率
```

### 8.4 无人物场景底图提示词

```
空场景背景图：{scene_desc}，{global_style}。
无人物，空镜，构图留白便于后期放角色，景别{shot_size}，光线{lighting}。
Negative: 人物, 角色, 脸, 文字, 水印, 模糊
```

### 8.5 融合图提示词（角色 + 场景）

```
参考图1 是角色立绘（严格保持其脸、发型、体型、服装不变），
参考图2 是场景底图（保持环境与光线）。
把该角色以 {pose} 姿态放在场景的 {position}，景别 {shot_size}，
情绪 {emotion}，人物与场景光影一致、比例自然，{global_style}。
Negative: 换脸, 换装, 多余人物, 文字, 水印, 变形, 模糊
```

### 8.6 TTS 音色说明（给 CosyVoice 的参数，不是大模型提示词）

- 角色 `voice.gender / pitch / speed` 映射到 CosyVoice 的音色/语速参数；有参考音频则走克隆。
- 台词文本直接送 TTS，不做改写；情绪不在这里表达（画面侧承担）。

### 8.7 唇同步说明

- 唇同步不使用文本提示词；输入为「人头图 + 音频 + 人脸框」，口型由音频驱动。

---

## 9. 给编程工具的开发任务书（可直接粘贴）

> 把下面整段贴给 IDE 编程助手 / 编码 Agent；它对应本仓库现有骨架，要求**增量实现、不推翻现有画布与 provider**。

### 9.1 任务总述

在 `~/PycharmProjects/ai-short-video` 现有 FastAPI + 节点图 DAG + worker 架构上，新增「故事 → 剧本 → 分镜/角色 → 角色图/场景图 → 配音 → 融合图 → 抠图 → 唇同步 → 缝合成片」流水线。后端 `.venv` 只放轻量调用代码；所有重模型通过 `toolcli/` 封装脚本调用 `~/tools` 下各自独立 conda 环境。

### 9.2 必须遵守的现有约定

- 节点类型只在 `app/services/node_specs.py` 注册；执行分发只改 `app/services/executor.py::execute_run`。
- 产物统一走 `services/storage.upload_file / probe_media`；工作目录用 `_work_dir(run_id)`，结束清理。
- provider 异常抛 `ProviderError`；并发分组在 `config.NODE_CONCURRENCY` 登记。
- flux 提示词必须英文（复用 `text_ark.translate_with_fallback`）；flux 参考图 ≤4 张。
- 结构化 LLM 调用要求 JSON，解析兜底去 ```json 代码块、取首尾花括号。

### 9.3 交付清单（按里程碑）

**M1 文本结构化（无重模型）**
1. 新增 `pipeline/contracts.py`：`Character / Shot / Storyboard` pydantic 模型与校验。
2. 新增节点 `script_expand`、`storyboard_parse`；provider 复用方舟 Chat；`prompts.py` 落 §8.1/§8.2 模板。
3. `node_specs.py` 注册两节点的输入/输出端口与参数；`executor.py` 加分发分支。
4. 验收：输入一段笑话，能产出含 characters/shots 的合法 JSON，字段齐全。

**M2 图像双轨（角色立绘 + 场景底图）**
1. 新增节点 `char_ref_gen`、`scene_bg_gen`，均走 `image_flux`；提示词模板 §8.3/§8.4。
2. 角色立绘 URL 回写角色卡；场景底图 URL 回写 shot。
3. 验收：每个角色出 1 张立绘，每个镜头出 1 张无人场景图；同一角色跨镜头复用同一立绘。

**M3 配音 + 时长回流**
1. 新增 `toolcli/cosyvoice/tts.sh`（env `cosyvoice`，工作目录 `~/tools/CosyVoice`，协议见 §5.3）。
2. 新增 `providers/tts_cosyvoice.py` 与节点 `tts_cosyvoice`；合成后 ffprobe 取时长回写 shot。
3. 新增 `pipeline/duration.py`：按 §4.4 规则输出镜头时长/运镜/是否多图。
4. 验收：每句台词出音频，`duration_sec` 正确；时长决策结果写入 shot.camera。

**M4 融合图 + 抠图**
1. 新增 `pipeline/fusion_refs.py` 组装 ≤4 张参考图；节点 `fusion_image` 走 flux 图生图。
2. 安装抠图环境到 `~/tools/matting`（见 §10）；新增 `toolcli/matting/segment.sh` 与 `providers/matting_rembg.py`、节点 `matting_face`，输出人头抠像 + bbox。
3. 验收：融合图人物与场景自然；抠像人头带 alpha，人脸框坐标可对齐回底图。

**M5 唇同步 + 缝合成片**
1. 新增 `toolcli/lip/musetalk.sh`（env `musetalk-mlx`）与 `toolcli/lip/flp.sh`（env `fasterliveportrait-mlx`）；`providers/lip_musetalk.py`、`providers/lip_flp.py`，节点 `lip_sync`，主备可切换。
2. 节点 `compose_shot`：ffmpeg 去背 + overlay 贴回底图 + 混音频 + 运镜/多图 xfade；输出单镜头成片。
3. 复用现有 `timeline` 节点 concat 全片。
4. 验收：成片中人物在原场景内开口说话，口型与音频对齐，背景不丢失；唇同步失败可降级为静态底图+音频镜头。

### 9.4 验收标准（全局）

- 端到端跑通一段 300 字以内笑话，产出一条 9:16 成片；每步中间产物可在画布/素材里查看。
- 任一镜头上游变更只重跑受影响镜头（脏节点指纹生效）。
- 重模型不写进后端 `requirements.txt`；`toolcli` 脚本可独立 `health` 探活。
- 关键失败均有降级路径，不出现整链中断且无提示。

### 9.5 不要做

- 不改现有画布交互、不重写 worker 队列；不引入云端数字人；不在本期做多角色同框口型交替。

---

## 10. 待安装：抠图工具（rembg / BiRefNet / isnet-anime）

落到 `~/tools/matting`，独立 conda env `matting`：

```bash
# 1. 建环境
conda create -n matting python=3.11 -y
conda activate matting

# 2. 安装 rembg（含 onnxruntime）与人像/动漫分割模型
pip install rembg onnxruntime opencv-python-headless pillow numpy

# 3. 模型权重首次推理时自动下载；如需离线，提前拉取：
#    isnet-anime（动漫向）、birefnet-general（写实向）
#    放到 rembg 缓存目录，或在脚本里指定本地权重路径

# 4. 工程内封装
#    toolcli/matting/segment.sh：激活 env，输入 {image_path, model: isnet-anime|birefnet}，
#    输出 {matte_path, bbox, person_layer_path}
```

人脸检测可复用环境内 `opencv` 的 Haar/DNN 人脸检测器，或接现有 `funasr`/人脸相关能力；首期用轻量检测器即可，后续再换更强模型。

---

## 11. 风险与优先级

| 风险 | 影响 | 应对 |
| --- | --- | --- |
| 24G 内存下 flux 与唇同步同时跑爆内存 | 进程被系统杀 | 调度层跨组互斥，图像组与唇同步组错峰；必要时串行 |
| MuseTalk 对侧脸/大角度头型口型差 | 说话镜头失真 | 抠图阶段尽量保正面头肩；失败切 FLP，再退化静态镜头 |
| flux 跨镜头人物漂移 | 角色不一致 | 每镜头都带同一立绘参考图；融合提示词锁脸锁服装 |
| CosyVoice 音色不贴合角色 | 出戏 | 留参考音频克隆入口；失败用默认音色并标记 |
| 长台词单镜头口型/画面割裂 | 观感差 | 超阈值自动切多镜头 + xfade 拼接 |

**MVP 建议顺序**：M1 → M2 → M3 → M5(静态底图+音频先跑通缝合) → M4 抠图 → M5 唇同步。先用「底图 + 运镜 + 音频」把整条缝合链路打通，再叠唇同步，降低早期调试难度。
