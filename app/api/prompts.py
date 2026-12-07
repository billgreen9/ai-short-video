"""提示词工具接口：编辑器保存/生成前的中译英"""
from fastapi import APIRouter
from pydantic import BaseModel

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
        # 生成前兜底：翻译失败沿用中文，执行侧仍会自动翻译
        return {"text": text}
