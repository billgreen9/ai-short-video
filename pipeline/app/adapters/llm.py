"""方舟 LLM 适配器（OpenAI 兼容 Chat Completions）。

凭证只读 `ai-writer/.env` 的 DOUBAO_*（见 config）。本适配器只做低层 HTTP 调用与
JSON 解析；剧本扩写 / 拆分镜的 Prompt 组装在 domain / prompts 层。
"""
from __future__ import annotations

import logging

import requests

from ..common.errors import ConfigError, ModelError
from ..common.jsonutil import parse_json
from ..config import settings

log = logging.getLogger(__name__)


class LlmAdapter:
    def __init__(self) -> None:
        self.base_url = settings.ark_base_url.rstrip("/")
        self.api_key = settings.ark_api_key
        self.model = settings.ark_model
        self.timeout = settings.llm_timeout
        self.max_retries = settings.llm_max_retries

    def _ensure_config(self) -> None:
        if not self.api_key:
            raise ConfigError("缺少方舟 LLM 凭证：未从 ai-writer/.env 读到 DOUBAO_API_KEY")

    def chat(self, system: str, user: str, *, json_mode: bool = False) -> str:
        self._ensure_config()
        url = f"{self.base_url}/chat/completions"
        payload: dict = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.7,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        last_exc: Exception | None = None
        for attempt in range(1, self.max_retries + 2):
            try:
                resp = requests.post(
                    url,
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                    timeout=self.timeout,
                )
                if resp.status_code >= 300:
                    raise ModelError(
                        f"方舟 LLM HTTP {resp.status_code}: {resp.text[:300]}"
                    )
                data = resp.json()
                choices = data.get("choices") or []
                if not choices:
                    raise ModelError(f"方舟 LLM 无 choices: {str(data)[:300]}")
                return choices[0]["message"]["content"]
            except (requests.RequestException, ModelError) as exc:
                last_exc = exc
                log.warning("LLM 调用失败 attempt=%d: %s", attempt, exc)
        raise ModelError(f"方舟 LLM 多次重试仍失败: {last_exc}")

    def chat_json(self, system: str, user: str) -> dict:
        """调用并解析为 dict；解析失败抛 InvalidOutput（由上层决定重修/降级）。"""
        content = self.chat(system, user, json_mode=True)
        return parse_json(content)
