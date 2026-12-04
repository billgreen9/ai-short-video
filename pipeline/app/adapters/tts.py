"""火山 TTS 适配器：经 video-cutter 阻塞式代理转发（云端，不占本机模型内存）。

- 代理接口：`POST {proxy}/api/sound/volc/tts-block`，单音色阻塞返回音频 URL + 实测时长。
- 本适配器只做低层 HTTP 调用与结果解析；音色选择 / 兜底 / 时长决策在 domain 层。
- 凭证由 video-cutter 侧持有，流水线不直连火山、不存 Key。
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import requests

from ..common.errors import ModelError
from ..config import settings

log = logging.getLogger(__name__)


@dataclass
class SpeechResult:
    url: str
    duration_sec: float
    speaker: str
    voice_name: str = ""
    sample_rate: int = 24000
    channels: int = 1
    fallback: bool = False
    file_id: str | None = None
    raw: dict | None = None


class TtsAdapter:
    def __init__(self) -> None:
        self.base_url = settings.tts_proxy_base.rstrip("/")
        self.timeout = settings.tts_timeout

    def health(self) -> bool:
        """探活 video-cutter 代理；不可达 / 非 2xx 返回 False，不抛异常。"""
        try:
            resp = requests.get(f"{self.base_url}/api/health", timeout=10)
            return resp.status_code < 300
        except requests.RequestException as exc:
            log.warning("TTS 代理探活失败: %s", exc)
            return False

    def synthesize(
        self,
        text: str,
        voice_type: str,
        *,
        speech_rate: int | None = None,
        loudness_rate: int | None = None,
        sample_rate: int | None = None,
        title: str = "",
    ) -> SpeechResult:
        payload = {
            "text": text,
            "voice_type": voice_type,
            "speech_rate": settings.tts_speech_rate if speech_rate is None else speech_rate,
            "loudness_rate": settings.tts_loudness_rate if loudness_rate is None else loudness_rate,
            "sample_rate": settings.tts_sample_rate if sample_rate is None else sample_rate,
            "title": title,
        }
        try:
            resp = requests.post(
                f"{self.base_url}/api/sound/volc/tts-block",
                json=payload,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise ModelError(f"TTS 代理连接失败: {exc}") from exc

        if resp.status_code >= 300:
            raise ModelError(f"TTS 代理 HTTP {resp.status_code}: {resp.text[:300]}")

        try:
            data = resp.json()
        except ValueError as exc:
            raise ModelError(f"TTS 代理返回非 JSON: {resp.text[:200]}") from exc

        if not data.get("success"):
            raise ModelError(f"TTS 代理合成失败: {data.get('detail') or data.get('message')}")

        body = data.get("data") or {}
        if not body.get("url"):
            raise ModelError("TTS 代理未返回音频 URL")

        return SpeechResult(
            url=body["url"],
            duration_sec=float(body.get("duration_sec") or 0.0),
            speaker=body.get("speaker") or voice_type,
            voice_name=body.get("voice_name") or "",
            sample_rate=int(body.get("sample_rate") or settings.tts_sample_rate),
            channels=int(body.get("channels") or 1),
            file_id=body.get("file_id"),
            raw=body,
        )
