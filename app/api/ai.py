"""画布 AI 助手：把自然语言需求整理成目标节点的出图提示词。"""
import json
import logging
import re

import requests
from fastapi import APIRouter
from pydantic import BaseModel, Field

from .. import config
from ..errors import ApiError

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/ai", tags=["ai"])

_SYSTEM_PROMPT = """你是短视频分镜画布的提示词助手，用户在用 AI 生成图片/视频。
你会收到画布节点清单（JSON）和目标节点（JSON，提示词会写回它），然后按用户的要求为目标节点写提示词。

节点清单每项字段：
- name：用户在界面上看到的节点名（如「图片3」「镜头 #1」），对话里都按这个名字指代节点；
- kind：image_gen=图片生成节点，video_gen=视频生成节点，image_asset=已上传的主体/素材图片；
- prompt：该节点当前的提示词（可能为空）。

规则：
1. 当用户提出生成或修改画面时，输出一条完整的、可直接出图的中文提示词：
   - 一个自然段：主体、动作、环境、构图、光线、风格都要写清；目标节点已有提示词时延续它的风格与设定；
   - 用户提到画布里的其他图片（如「图片3坐在图片2的被告席上」）时，把这些节点的 name 按引用顺序放进 refs；
     并在提示词中按同一顺序用「图1」「图2」指代它们（图1 = refs 的第一个），写清每张引用图承担的角色，
     例如「图1中的人物坐在图2的被告席上」；
   - 只引用清单里真实存在的 name，不要编造节点；用户提到的名字不存在时，在 reply 里指出可用名字；
   - 提示词正文不要编号、不要 markdown、不要引号。
2. 当用户只是闲聊、问问题或信息不足时：prompt 返回空字符串，refs 返回空数组，reply 简短回应或在必要时反问。
3. reply 用简体中文，1~3 句，说明你写了什么提示词、引用了哪几张图，或者还缺什么信息。
4. 只输出 JSON 对象，不要代码块，不要多余文字：
{"reply": "...", "prompt": "...", "refs": ["图片3", "图片2"]}"""


class ChatNode(BaseModel):
    id: str
    kind: str
    name: str
    prompt: str = ""


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatIn(BaseModel):
    message: str
    history: list[ChatMessage] = Field(default_factory=list)
    nodes: list[ChatNode] = Field(default_factory=list)
    target: ChatNode | None = None


def _ark_chat(messages: list[dict], json_mode: bool = True) -> str:
    if not config.ARK_PROMPT_API_KEY:
        raise ApiError("AI_NOT_CONFIGURED", "未配置 ARK_API_KEY，无法使用画布助手", 503)
    payload: dict = {
        "model": config.ARK_PROMPT_MODEL,
        "messages": messages,
        "temperature": 0.6,
        "max_tokens": 1600,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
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
        raise ApiError("AI_REQUEST_FAILED", f"AI 服务请求失败：{exc}", 502) from exc
    if response.status_code != 200:
        # 个别模型不支持 JSON 模式：去掉 response_format 重试一次
        if json_mode and response.status_code in (400, 404):
            return _ark_chat(messages, json_mode=False)
        raise ApiError(
            "AI_REQUEST_FAILED",
            f"AI 服务返回 {response.status_code}：{response.text[:300]}",
            502,
        )
    try:
        return str(response.json()["choices"][0]["message"]["content"] or "")
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise ApiError(
            "AI_BAD_RESPONSE", f"AI 返回解析失败：{response.text[:300]}", 502
        ) from exc


def _parse_json_object(text: str) -> dict:
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.lstrip().lower().startswith("json"):
            raw = raw.lstrip()[4:]
    for candidate in (raw, raw[raw.find("{"): raw.rfind("}") + 1] if "{" in raw and "}" in raw else ""):
        if not candidate:
            continue
        try:
            data = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(data, dict):
            return data
    raise ApiError("AI_BAD_RESPONSE", f"AI 返回格式异常：{text[:200]}", 502)


@router.post("/chat")
def chat(payload: ChatIn) -> dict:
    message = (payload.message or "").strip()
    if not message:
        raise ApiError("BAD_REQUEST", "请输入内容")

    context = {
        "节点": [
            {
                "name": node.name,
                "kind": node.kind,
                "prompt": (node.prompt or "").strip()[:800],
            }
            for node in payload.nodes
        ],
        "目标节点": (
            {
                "name": payload.target.name,
                "kind": payload.target.kind,
                "prompt": (payload.target.prompt or "").strip()[:800],
            }
            if payload.target
            else None
        ),
    }
    messages: list[dict] = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "system", "content": "画布上下文（JSON）：\n" + json.dumps(context, ensure_ascii=False)},
    ]
    for item in payload.history[-8:]:
        content = (item.content or "").strip()
        if content and item.role in ("user", "assistant"):
            messages.append({"role": item.role, "content": content[:2000]})
    messages.append({"role": "user", "content": message})

    data = _parse_json_object(_ark_chat(messages))
    reply = str(data.get("reply") or "").strip()
    prompt = str(data.get("prompt") or "").strip()
    # 名称比对前去掉所有空白：「图片3」与真名「图片 3」视为同一个，命中后返回真名（见 agreed A-08）
    known = {re.sub(r"\s+", "", node.name): node.name for node in payload.nodes}
    refs: list[str] = []
    for item in data.get("refs") or []:
        real = known.get(re.sub(r"\s+", "", str(item)))
        if real:
            refs.append(real)
    if not reply and not prompt:
        raise ApiError("AI_BAD_RESPONSE", "AI 返回为空，请重试", 502)
    return {"reply": reply or "已生成提示词。", "prompt": prompt, "refs": refs}
