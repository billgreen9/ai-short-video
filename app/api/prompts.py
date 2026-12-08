"""提示词工具接口：编辑器保存/生成前的中译英"""
from fastapi import APIRouter
from pydantic import BaseModel

from ..errors import ApiError
from ..services.providers import ProviderError, text_ark

router = APIRouter(prefix="/api/prompts", tags=["prompts"])


class TranslateEnIn(BaseModel):
    text: str


@router.post("/translate-en")
def translate_en(payload: TranslateEnIn) -> dict[str, str]:
    text = (payload.text or "").strip()
    if not text:
        return {"text": ""}
    try:
        return {"text": text_ark.translate_to_english(text)}
    except ProviderError as exc:
        # 必须以失败返回：以前 200 回中文原文，前端会把中文写进英文层并标记已同步，flux 不再重试
        raise ApiError("TRANSLATE_FAILED", f"翻译失败：{exc}", 502) from exc


@router.post("/translate-zh")
def translate_zh(payload: TranslateEnIn) -> dict[str, str]:
    """英文提示词 → 中文编辑稿（节点上切到「中文」视图时按需生成）。"""
    text = (payload.text or "").strip()
    if not text:
        return {"text": ""}
    try:
        return {"text": text_ark.translate_to_chinese(text)}
    except ProviderError as exc:
        return {"text": ""}
