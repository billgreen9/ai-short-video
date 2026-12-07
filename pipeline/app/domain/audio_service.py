"""配音与时长分析领域服务（Phase 4）。

- 经 video-cutter 阻塞代理调火山 TTS；角色 ↔ 音色映射，主音色失败可换默认音色兜底。
- 音频落 `pl_asset`（AUDIO）留档；回填镜头 `audio_url / audio_duration_sec / duration_sec`。
- 时长以代理 ffprobe 实测为准（不以 LLM 预估为准）；按时长定运镜与是否需要多图变体。
- 单个镜头失败置 `FAILED`，不中断其他镜头。
"""
from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from ..adapters.tts import SpeechResult, TtsAdapter
from ..common.errors import NotFound
from ..config import settings
from ..db.models import Asset, Character, Shot, Story
from .asset_service import _next_version

log = logging.getLogger(__name__)


# ---------- 音色映射 ----------

def _gender_of(char: Character | None) -> str:
    if char is None:
        return "neutral"
    voice = char.voice or {}
    gender = str(voice.get("gender") or "").strip().lower()
    if gender in ("male", "m", "男", "男性", "男声"):
        return "male"
    if gender in ("female", "f", "女", "女性", "女声"):
        return "female"
    blob = " ".join([char.traits or "", char.personality or "", char.appearance or ""])
    if "男" in blob:
        return "male"
    if "女" in blob:
        return "female"
    return "neutral"


def _default_voice(gender: str) -> str:
    if gender == "male":
        return settings.default_voice_male
    if gender == "female":
        return settings.default_voice_female
    return settings.default_voice_neutral


def _resolve_voice(char: Character | None) -> tuple[str, str]:
    """返回 (voice_type, 兜底分组)。角色 voice.voice_id 优先，否则按性别取默认音色。"""
    gender = _gender_of(char)
    preferred = ""
    if char is not None:
        preferred = str((char.voice or {}).get("voice_id") or "").strip()
    fallback = _default_voice(gender)
    return (preferred or fallback), gender


def _voice_method(char: Character | None) -> str:
    """返回配音方式：volcano / cosyvoice_zero_shot。"""
    if char is None:
        return "volcano"
    voice = char.voice or {}
    method = str(voice.get("voice_method") or "volcano").strip().lower()
    if method in ("cosyvoice", "cosyvoice_zero_shot", "zero_shot", "clone"):
        return "cosyvoice_zero_shot"
    return "volcano"


# ---------- 时长 / 运镜决策（设计 §7.6）----------

def _decide_motion(audio_duration: float, has_dialogue: bool) -> tuple[str, bool]:
    if not has_dialogue:
        return "static", False
    if audio_duration <= 3.0:
        return "static", False
    if audio_duration <= 8.0:
        return "slow_push", False
    return "pan", True


def _record_audio_asset(
    session: Session,
    *,
    story_id: int,
    shot: Shot,
    result: SpeechResult,
) -> Asset:
    version = _next_version(session, story_id, "AUDIO", "shot", shot.shot_id)
    model_name = "volc-tts" if result.method == "volcano" else "cosyvoice"
    model_params = {
        "speaker": result.speaker,
        "voice_name": result.voice_name,
        "sample_rate": result.sample_rate,
        "channels": result.channels,
        "duration_sec": result.duration_sec,
        "fallback": result.fallback,
        "method": result.method,
    }
    if result.method == "volcano":
        model_params["speech_rate"] = settings.tts_speech_rate
        model_params["loudness_rate"] = settings.tts_loudness_rate
    asset = Asset(
        story_id=story_id,
        asset_type="AUDIO",
        ref_type="shot",
        ref_id=shot.shot_id,
        version=version,
        url=result.url,
        model_name=model_name,
        model_params=model_params,
        source_asset_ids=[],
        review_status="APPROVED",
    )
    session.add(asset)
    session.flush()
    return asset


def _voice_for_shot(session: Session, story: Story, shot: Shot) -> tuple[str, str, Character | None]:
    char_map = {c.char_id: c for c in story.characters}
    speaker = char_map.get(shot.speaker_id or "")
    voice_type, gender = _resolve_voice(speaker)
    return voice_type, gender, speaker


def _produce_shot_audio(
    session: Session,
    *,
    story: Story,
    shot: Shot,
    adapter: TtsAdapter,
    force: bool = False,
) -> dict:
    text = (shot.dialogue or "").strip()
    if not text:
        # 无台词：不配 TTS，按默认静默时长与静态运镜给决策。
        shot.audio_url = None
        shot.audio_duration_sec = None
        shot.duration_sec = settings.silent_shot_duration
        shot.camera_motion, shot.need_multi_image = _decide_motion(0.0, False)
        shot.status = "READY"
        session.commit()
        return {"shot_id": shot.shot_id, "status": "READY", "reason": "silent"}

    # 断点恢复：已有配音且就绪，非强制时复用，不重复调云端 TTS。
    if not force and shot.audio_url and shot.status == "READY":
        return {"shot_id": shot.shot_id, "status": "READY", "reason": "reused"}

    char_map = {c.char_id: c for c in story.characters}
    speaker = char_map.get(shot.speaker_id or "")
    method = _voice_method(speaker)

    result: SpeechResult | None = None
    last_exc: Exception | None = None

    if method == "cosyvoice_zero_shot":
        # CosyVoice 零样本克隆
        voice_config = speaker.voice or {} if speaker else {}
        prompt_wav_path = str(voice_config.get("clone_audio_path") or "").strip()
        prompt_text = str(voice_config.get("clone_text") or "").strip()

        if not prompt_wav_path:
            log.error("镜头 %s 配音方式=cosyvoice_zero_shot 但缺少 clone_audio_path", shot.shot_id)
            shot.status = "FAILED"
            session.commit()
            return {"shot_id": shot.shot_id, "status": "FAILED", "error": "缺少克隆参考音频路径"}

        try:
            result = adapter.synthesize_zero_shot(
                text, prompt_wav_path, prompt_text, title=shot.shot_id
            )
        except Exception as exc:
            last_exc = exc
            log.error("镜头 %s CosyVoice 合成失败: %s", shot.shot_id, exc)
    else:
        # 火山 TTS
        voice_type, gender, _speaker = _voice_for_shot(session, story, shot)
        fallback_voice = _default_voice(gender)
        allow_fallback = settings.tts_voice_fallback and voice_type != fallback_voice

        for attempt_voice in ([voice_type, fallback_voice] if allow_fallback else [voice_type]):
            try:
                result = adapter.synthesize(text, attempt_voice, title=shot.shot_id)
                result.fallback = attempt_voice != voice_type
                break
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                log.warning("镜头 %s 音色 %s 合成失败: %s", shot.shot_id, attempt_voice, exc)

    if result is None:
        shot.status = "FAILED"
        session.commit()
        log.error("镜头 %s 配音失败: %s", shot.shot_id, last_exc)
        return {"shot_id": shot.shot_id, "status": "FAILED", "error": str(last_exc)[:300]}

    audio_asset = _record_audio_asset(session, story_id=story.id, shot=shot, result=result)

    shot.audio_url = result.url
    shot.audio_duration_sec = round(result.duration_sec, 3)
    shot.duration_sec = round(result.duration_sec + settings.pre_roll + settings.post_roll, 3)
    shot.camera_motion, shot.need_multi_image = _decide_motion(result.duration_sec, True)
    shot.status = "READY"
    session.commit()
    return {
        "shot_id": shot.shot_id,
        "status": "READY",
        "audio_asset_id": audio_asset.id,
        "duration_sec": shot.duration_sec,
        "fallback": result.fallback,
    }


def synthesize_story_audio(session: Session, story_id: int) -> dict:
    story = session.get(Story, story_id)
    if story is None:
        raise NotFound(f"故事不存在: {story_id}")
    adapter = TtsAdapter()
    summary: dict[str, str] = {}

    for shot in sorted(story.shots, key=lambda x: x.sequence):
        outcome = _produce_shot_audio(session, story=story, shot=shot, adapter=adapter, force=False)
        summary[shot.shot_id] = outcome["status"]

    story.status = "AUDIO_READY"
    session.commit()
    return summary


def regenerate_shot_audio(session: Session, shot_id: int) -> dict:
    shot = session.get(Shot, shot_id)
    if shot is None:
        raise NotFound(f"镜头不存在: {shot_id}")
    story = session.get(Story, shot.story_id)
    if story is None:
        raise NotFound(f"故事不存在: {shot.story_id}")
    adapter = TtsAdapter()
    outcome = _produce_shot_audio(session, story=story, shot=shot, adapter=adapter, force=True)
    return outcome
