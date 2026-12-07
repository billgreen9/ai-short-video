"""提示词翻译：调用火山方舟豆包模型把画面描述转为英文（flux 引擎使用）"""
import logging
import re

import requests

from ... import config
from . import ProviderError

log = logging.getLogger(__name__)

_CJK = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")

_SYSTEM_PROMPT = (
    "你是文生图/图像编辑提示词翻译器。把用户给出的画面描述翻译成简洁、具体的英文提示词，"
    "保留人物、风格、镜头、光线、构图等关键词；"
    "描述里出现「图1、参考图1、第一张图」这类指代时，统一译为 image 1、image 2。"
    "只输出译文本身，不要引号、解释或前后缀。"
)

_SYSTEM_PROMPT_ZH = (
    "你是画面提示词翻译器。把用户给出的英文图像/视频生成提示词翻译成简洁、通俗的中文，"
    "保留人物、风格、镜头、光线、构图等信息；image 1、image 2 这类指代保持不变。"
    "只输出译文本身，不要引号、解释或前后缀。"
)


def has_chinese(text: str) -> bool:
    return bool(_CJK.search(text or ""))


def translate_to_english(prompt: str, model: str | None = None) -> str:
    """把提示词翻译为英文；纯英文原样返回。model 为空时用服务端默认模型。"""
    if not has_chinese(prompt):
        return prompt
    if not config.ARK_PROMPT_API_KEY:
        raise ProviderError("未配置 ARK_API_KEY，无法把提示词翻译为英文")
    payload = {
        "model": (model or "").strip() or config.ARK_PROMPT_MODEL,
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.1,
    }
    try:
        response = requests.post(
            f"{config.ARK_BASE_URL}/chat/completions",
            headers={
                "Authorization": f"Bearer {config.ARK_PROMPT_API_KEY}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=config.ARK_PROMPT_TIMEOUT,
        )
    except requests.RequestException as exc:
        raise ProviderError(f"提示词翻译请求失败: {exc}") from exc
    if response.status_code != 200:
        raise ProviderError(
            f"提示词翻译返回 {response.status_code}: {response.text[:300]}"
        )
    try:
        content = response.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise ProviderError(f"提示词翻译响应解析失败: {response.text[:300]}") from exc
    translated = str(content or "").strip().strip('"“”')
    if not translated:
        raise ProviderError("提示词翻译返回空结果")
    return translated


def translate_with_fallback(prompt: str, model: str | None = None) -> str:
    """翻译失败不阻塞出图：记录告警并使用原提示词。"""
    try:
        return translate_to_english(prompt, model)
    except ProviderError as exc:
        log.warning("提示词翻译失败，改用原提示词: %s", exc)
        return prompt


def translate_to_chinese(prompt: str, model: str | None = None) -> str:
    """把英文提示词翻译为中文（编辑面板展示用）；已含中文原样返回。"""
    if has_chinese(prompt):
        return prompt
    if not config.ARK_PROMPT_API_KEY:
        raise ProviderError("未配置 ARK_API_KEY，无法把提示词翻译为中文")
    payload = {
        "model": (model or "").strip() or config.ARK_PROMPT_MODEL,
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT_ZH},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.1,
    }
    try:
        response = requests.post(
            f"{config.ARK_BASE_URL}/chat/completions",
            headers={
                "Authorization": f"Bearer {config.ARK_PROMPT_API_KEY}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=config.ARK_PROMPT_TIMEOUT,
        )
    except requests.RequestException as exc:
        raise ProviderError(f"提示词翻译请求失败: {exc}") from exc
    if response.status_code != 200:
        raise ProviderError(
            f"提示词翻译返回 {response.status_code}: {response.text[:300]}"
        )
    try:
        content = response.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise ProviderError(f"提示词翻译响应解析失败: {response.text[:300]}") from exc
    translated = str(content or "").strip().strip('"“”')
    if not translated:
        raise ProviderError("提示词翻译返回空结果")
    return translated
