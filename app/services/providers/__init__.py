"""Provider 层：所有模型/媒体能力的统一出口"""


class ProviderError(Exception):
    """下游推理或媒体处理失败"""
