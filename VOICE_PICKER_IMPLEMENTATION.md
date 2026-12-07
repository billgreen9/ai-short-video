# 角色配音选择功能

## 功能概述

在 ai-short-video 的角色审核阶段（Assets 页面），为每个角色添加了配音选择功能，支持两种配音方式：

1. **火山音色**：从 93 个预置音色中选择（云端 TTS）
2. **声音克隆**：上传音频文件，使用 CosyVoice 零样本克隆（本地）

配音配置会融入故事成片流程：角色审核时选择配音 → 音频生成阶段自动使用配置的配音方式。

## 实现内容

### 后端改动

#### 1. 数据模型支持
- `app/domain/story_service.py`: 将 `voice` 字段加入 `EDITABLE` 白名单
- `app/api/routes.py`: `EditRequest` 添加 `voice: dict[str, Any] | None` 字段

#### 2. TTS 适配器扩展
- `app/adapters/tts.py`: 
  - 新增 `synthesize_zero_shot()` 方法，调用 video-cutter 的 CosyVoice 零样本克隆
  - `SpeechResult` 添加 `method` 字段（`volcano` / `cosyvoice_zero_shot`）
  - 克隆音频写入临时文件 → 上传 asset-store → 返回 URL

#### 3. 音频服务支持双引擎
- `app/domain/audio_service.py`:
  - 新增 `_voice_method()` 函数，从 `character.voice.voice_method` 读取配音方式
  - `_produce_shot_audio()` 根据 `voice_method` 选择引擎：
    - `volcano`: 调用 `adapter.synthesize()`（云端异步）
    - `cosyvoice_zero_shot`: 调用 `adapter.synthesize_zero_shot()`（本地流式）
  - `_record_audio_asset()` 根据 `result.method` 设置 `model_name` 和 `model_params`

#### 4. API 端点
- `GET /api/pipeline/voices`: 列出可用音色（火山内置 + 自定义）
- `POST /api/pipeline/voices/preview`: 火山音色预览
- `POST /api/pipeline/voices/clone`: 上传音频创建自定义音色（video-cutter 代理）
- `POST /api/pipeline/upload`: 上传文件到 asset-store（用于克隆参考音频）

### 前端改动

#### 1. API 客户端
- `webapp/src/api.ts`:
  - 添加 `VoiceInfo` 类型
  - 添加 `listVoices()`, `previewVoice()`, `cloneVoice()` 方法
  - 修复 `call()` 函数支持 FormData

#### 2. VoicePicker 组件
- `webapp/src/components/VoicePicker.tsx`:
  - 双标签页：火山音色 / 声音克隆
  - 火山音色：浏览 93 个预置音色，试听，选择
  - 声音克隆：上传音频文件 + 参考文本 → 保存到 `character.voice`
  - 配音配置存储格式：
    ```json
    {
      "voice_id": "zh_male_m191_uranus_bigtts",  // 火山音色 ID
      "voice_method": "volcano",                   // 或 "cosyvoice_zero_shot"
      "gender": "男",
      "clone_audio_path": "/path/to/ref.wav",     // 克隆参考音频路径
      "clone_text": "参考音频中说的文本"
    }
    ```

#### 3. 集成到 Assets 页面
- `webapp/src/views/Assets.tsx`: 替换只读音色显示为 VoicePicker 组件

## 成片流程集成

```
① DRAFT → ② SCRIPT → ③ ASSETS（角色审核 + 配音选择）
                              ↓
                    character.voice = {voice_method, voice_id, clone_audio_path, ...}
                              ↓
                    ④ COMPOSITION → ⑤ TALKING（AUDIO 任务）
                              ↓
                    audio_service._produce_shot_audio()
                              ↓
                    根据 voice_method 选择引擎：
                    - volcano → adapter.synthesize()
                    - cosyvoice_zero_shot → adapter.synthesize_zero_shot()
                              ↓
                    生成音频 → 上传 asset-store → 记录 Asset
```

## 使用流程

1. 进入故事的第 ③ 阶段（ASSETS - 角色定妆图审核）
2. 在角色卡片中找到「配音」行
3. 点击「选择配音」按钮打开音色选择面板
4. **火山音色**：浏览/搜索 → 试听 → 选择
5. **声音克隆**：上传音频 + 填写参考文本 → 自动保存配置
6. 继续推进到 ⑤ TALKING 阶段，AUDIO 任务自动使用配置的配音方式

## 技术细节

### 配音方式判断
```python
def _voice_method(char: Character | None) -> str:
    method = str((char.voice or {}).get("voice_method") or "volcano").strip().lower()
    if method in ("cosyvoice", "cosyvoice_zero_shot", "zero_shot", "clone"):
        return "cosyvoice_zero_shot"
    return "volcano"
```

### CosyVoice 零样本克隆流程
1. 前端上传参考音频到 `/api/pipeline/upload` → 返回本地路径
2. 保存路径到 `character.voice.clone_audio_path`
3. AUDIO 任务执行时，`synthesize_zero_shot()` 读取参考音频
4. 调用 video-cutter `/api/voice/zero-shot` → CosyVoice 本地推理
5. 返回 WAV 流 → 写入临时文件 → 上传 asset-store → 返回 URL

### 依赖服务
- **video-cutter**（:8026）：TTS 代理，封装火山 TTS 和 CosyVoice
- **CosyVoice**（:50001）：本地声音克隆模型（v2 或 v3）
- **asset-store**（:8083）：素材存储

## 测试验证

- ✅ 火山音色列表获取（93 个）
- ✅ CosyVoice 零样本克隆（video-cutter → CosyVoice）
- ✅ Pipeline TTS 适配器 `synthesize_zero_shot()` 工作正常
- ✅ 角色配音配置保存（voice_method=cosyvoice_zero_shot）
- ✅ AUDIO 任务使用 CosyVoice 生成音频（job 21 DONE, asset 148）

## 已知限制

1. **火山 TTS 任务卡死**：submit 成功但 query 永远 status=1，建议优先使用 CosyVoice
2. **CosyVoice v3 有 bug**：kernel size > input size，已切换到 v2
3. **声音克隆需要参考音频**：用户需上传清晰的参考音频文件
4. **本地模型占用 MPS 内存**：CosyVoice 运行时不能同时跑 FLUX/qwen-image

## 后续优化建议

1. 添加音色收藏功能
2. 支持批量为多个角色设置配音
3. 在 Script 阶段（角色编辑）也提供配音选择
4. 添加音色 A/B 对比功能
5. 缓存音色列表，减少 API 调用
6. 支持 CosyVoice SFT 模式（使用预置音色 + 参考音频调整输出规格）
