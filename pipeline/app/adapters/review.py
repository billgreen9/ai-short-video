"""看图审核适配器（ReviewAdapter）。

- `settings.review_enabled=false`：跳过 VL，候选图自动通过（留档 reviewer_model=skipped）；
- 启用时优先本地 qwen-vl（50021，OpenAI 兼容 vision）；VL 不可用 / 返回不可解析时，
  降级为规则占位通过（reviewer_model=rule-placeholder），不阻塞 MVP 链路；
- 只给结论 + 结构化意见，不改图。
"""
from __future__ import annotations

import base64
import logging
from dataclasses import dataclass, field

import requests

from ..common.errors import ModelError
from ..common.jsonutil import parse_json
from ..config import settings
from ..prompts.image import ASSET_TYPE_LABEL, REVIEW_SYSTEM, REVIEW_USER_TEMPLATE

log = logging.getLogger(__name__)


@dataclass
class ReviewResult:
    passed: bool
    score: int = 0
    issues: list[dict] = field(default_factory=list)
    repair_suggestion: list[str] = field(default_factory=list)
    reviewer_model: str = ""
    raw: dict = field(default_factory=dict)


class ReviewAdapter:
    def review(self, asset_type: str, image_path: str, context: str) -> ReviewResult:
        if not settings.review_enabled:
            return ReviewResult(
                passed=True,
                score=100,
                reviewer_model="skipped",
                raw={"review_enabled": False},
            )
        try:
            return self._review_with_vl(asset_type, image_path, context)
        except Exception as exc:  # noqa: BLE001  降级占位
            log.warning("VL 审核不可用，降级规则占位通过: %s", exc)
            return ReviewResult(
                passed=True,
                score=70,
                reviewer_model="rule-placeholder",
                raw={"fallback": True, "error": str(exc)[:300]},
            )

    def _review_with_vl(self, asset_type: str, image_path: str, context: str) -> ReviewResult:
        with open(image_path, "rb") as fh:
            b64 = base64.b64encode(fh.read()).decode("ascii")
        data_url = f"data:image/png;base64,{b64}"
        label = ASSET_TYPE_LABEL.get(asset_type, asset_type)
        user_text = REVIEW_USER_TEMPLATE.format(
            asset_type=label,
            context=context or "（无额外描述）",
        )
        payload = {
            "model": settings.vl_model,
            "messages": [
                {"role": "system", "content": REVIEW_SYSTEM},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_text},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                },
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.2,
        }
        resp = requests.post(
            f"{settings.qwen_vl_base.rstrip('/')}/v1/chat/completions",
            json=payload,
            timeout=settings.image_timeout,
        )
        if resp.status_code >= 300:
            raise ModelError(f"VL 审核 HTTP {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            raise ModelError("VL 审核无 choices")
        content = choices[0]["message"]["content"]
        parsed = parse_json(content)
        return self._normalize(parsed, reviewer_model=settings.vl_model, raw=data)

    @staticmethod
    def _normalize(parsed: dict, *, reviewer_model: str, raw: dict) -> ReviewResult:
        issues = parsed.get("issues") or []
        if isinstance(issues, dict):
            issues = [issues]
        suggestions = parsed.get("repair_suggestion") or []
        if isinstance(suggestions, str):
            suggestions = [suggestions]
        try:
            score = int(parsed.get("score") or 0)
        except (TypeError, ValueError):
            score = 0
        return ReviewResult(
            passed=bool(parsed.get("passed", False)),
            score=max(0, min(100, score)),
            issues=[
                {"type": str(i.get("type", "OTHER")), "description": str(i.get("description", ""))}
                for i in issues
                if isinstance(i, dict)
            ],
            repair_suggestion=[str(s) for s in suggestions],
            reviewer_model=reviewer_model,
            raw=raw,
        )
