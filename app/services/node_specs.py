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
        "inputs": [{"port": "in", "type": "any", "label": "输入"}],
        "outputs": [{"port": "image", "type": "image", "label": "图片"}],
        "params": [
            {
                "key": "model",
                "label": "模型",
                "type": "select",
                "options": ["flux", "qwen-image2.1", "minimax_h3", "volcano"],
                "default": "flux",
            },
            {
                "key": "ratio",
                "label": "比例",
                "type": "select",
                "options": ["16:9", "9:16", "1:1", "4:3", "3:4"],
                "default": "16:9",
            },
            {
                "key": "size",
                "label": "尺寸",
                "type": "select",
                "options": [
                    "256x144", "480x270", "640x360", "854x480", "960x540",
                    "1280x720", "1920x1080",
                    "144x256", "270x480", "360x640", "480x854", "540x960",
                    "720x1280", "1080x1920",
                    "320x320", "480x480", "512x512", "720x720", "1024x1024",
                    "1280x1280", "1920x1920",
                    "640x480", "480x640",
                ],
                "default": "854x480",
            },
        ],
        "concurrency": "image",
    },
    {
        "type": "video_gen",
        "label": "视频",
        "category": "gen",
        "inputs": [{"port": "in", "type": "any", "label": "输入"}],
        "outputs": [{"port": "video", "type": "video", "label": "视频"}],
        "params": [
            {
                "key": "engine",
                "label": "引擎",
                "type": "select",
                "options": ["volcano", "minimax_h3", "ffmpeg"],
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
            {
                "key": "ratio",
                "label": "比例",
                "type": "select",
                "options": ["21:9", "16:9", "4:3", "1:1", "3:4", "9:16"],
                "default": "9:16",
            },
            {
                "key": "resolution",
                "label": "分辨率",
                "type": "select",
                "options": ["480P", "720P", "1080P", "768P", "2K"],
                "default": "480P",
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
        "inputs": [{"port": "in", "type": "any", "label": "输入"}],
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
