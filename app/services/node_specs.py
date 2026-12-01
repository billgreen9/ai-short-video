"""节点类型注册表：前后端唯一契约，新增节点类型只改这里"""

NODE_SPECS: list[dict] = [
    {
        "type": "text",
        "label": "文本",
        "category": "basic",
        "inputs": [],
        "outputs": [{"port": "text", "type": "text", "label": "文本"}],
        "params": [],
        "concurrency": "text",
    },
    {
        "type": "image_asset",
        "label": "主体节点",
        "category": "asset",
        "inputs": [],
        "outputs": [{"port": "image", "type": "image", "label": "图片"}],
        "params": [],
        "concurrency": "asset",
    },
    {
        "type": "video_asset",
        "label": "视频素材",
        "category": "asset",
        "inputs": [],
        "outputs": [{"port": "video", "type": "video", "label": "视频"}],
        "params": [],
        "concurrency": "asset",
    },
    {
        "type": "image_gen",
        "label": "图片",
        "category": "gen",
        "inputs": [
            {"port": "text", "type": "text", "label": "提示词", "required": False, "maxEdges": 1},
            {"port": "image", "type": "image", "label": "参考图", "required": False, "maxEdges": 8},
        ],
        "outputs": [{"port": "image", "type": "image", "label": "图片"}],
        "params": [
            {
                "key": "model",
                "label": "模型",
                "type": "select",
                "options": ["qwen-image2.1"],
                "default": "qwen-image2.1",
            },
            {
                "key": "ratio",
                "label": "比例",
                "type": "select",
                "options": ["9:16", "16:9", "1:1", "3:4", "4:3"],
                "default": "9:16",
            },
            {
                "key": "quality",
                "label": "清晰度",
                "type": "select",
                "options": ["1K", "2K"],
                "default": "1K",
            },
        ],
        "concurrency": "image",
    },
    {
        "type": "video_gen",
        "label": "视频",
        "category": "gen",
        "inputs": [
            {"port": "image", "type": "image", "label": "图片", "required": False, "maxEdges": 1},
            {"port": "text", "type": "text", "label": "提示词", "required": False, "maxEdges": 1},
        ],
        "outputs": [{"port": "video", "type": "video", "label": "视频"}],
        "params": [
            {
                "key": "engine",
                "label": "引擎",
                "type": "select",
                "options": ["flux", "volcano", "ffmpeg"],
                "default": "ffmpeg",
            },
            {
                "key": "motion",
                "label": "运镜",
                "type": "select",
                "options": ["zoom_in", "zoom_out", "pan_left", "pan_right", "pan_up", "pan_down"],
                "default": "zoom_in",
            },
            {"key": "duration", "label": "时长(秒)", "type": "number", "default": 5},
            {"key": "fps", "label": "帧率", "type": "select", "options": [24, 30], "default": 30},
            {
                "key": "size",
                "label": "尺寸",
                "type": "select",
                "options": ["1024x1024", "768x1344", "1344x768"],
                "default": "768x1344",
            },
        ],
        "concurrency": "video",
    },
    {
        "type": "audio_asset",
        "label": "音频",
        "category": "asset",
        "inputs": [],
        "outputs": [{"port": "audio", "type": "audio", "label": "音频"}],
        "params": [],
        "concurrency": "asset",
    },
    {
        "type": "note",
        "label": "便签",
        "category": "basic",
        "inputs": [],
        "outputs": [],
        "params": [],
        "concurrency": "text",
    },
    {
        "type": "timeline",
        "label": "时间线",
        "category": "gen",
        "inputs": [
            {"port": "video", "type": "video", "label": "视频片段", "required": True, "maxEdges": 8},
            {"port": "audio", "type": "audio", "label": "音频", "required": False, "maxEdges": 1},
        ],
        "outputs": [{"port": "video", "type": "video", "label": "视频"}],
        "params": [],
        "concurrency": "video",
    },
]

SPEC_BY_TYPE: dict[str, dict] = {spec["type"]: spec for spec in NODE_SPECS}

# 具备生成能力（可被点击「生成」）的节点类型
GENERATIVE_TYPES = {"image_gen", "video_gen", "timeline"}


def get_spec(node_type: str) -> dict | None:
    return SPEC_BY_TYPE.get(node_type)
