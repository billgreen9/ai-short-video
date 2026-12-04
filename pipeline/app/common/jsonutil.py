"""JSON 抽取：容忍模型输出 ```json 代码块或前后缀说明文字。"""
from __future__ import annotations

import json
import re

from ..common.errors import InvalidOutput

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


def parse_json(text: str) -> dict:
    if not text or not text.strip():
        raise InvalidOutput("LLM 返回为空")

    candidate = text.strip()
    fence = _FENCE_RE.search(candidate)
    if fence:
        candidate = fence.group(1).strip()

    # 直接解析
    try:
        data = json.loads(candidate)
        return data if isinstance(data, dict) else {"data": data}
    except json.JSONDecodeError:
        pass

    # 截取首个 { 到末次 }
    start, end = candidate.find("{"), candidate.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            data = json.loads(candidate[start : end + 1])
            return data if isinstance(data, dict) else {"data": data}
        except json.JSONDecodeError as exc:
            raise InvalidOutput(f"LLM 输出不是合法 JSON: {exc}") from exc

    raise InvalidOutput("无法从 LLM 输出中解析 JSON")
