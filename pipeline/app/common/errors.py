"""统一错误分类（对应 ToolRunner / Adapter 错误码）。"""


class PipelineError(Exception):
    """流水线基础异常，带错误码与 HTTP 建议状态码。"""

    code = "INTERNAL"
    http_status = 500

    def __init__(self, message: str, *, code: str | None = None, detail: dict | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        self.detail = detail or {}


class ConfigError(PipelineError):
    code = "CONFIG_ERROR"
    http_status = 500


class ToolNotFound(PipelineError):
    code = "TOOL_NOT_FOUND"
    http_status = 500


class ToolTimeout(PipelineError):
    code = "TIMEOUT"
    http_status = 504


class ModelError(PipelineError):
    code = "MODEL_ERROR"
    http_status = 502


class InvalidOutput(PipelineError):
    code = "INVALID_OUTPUT"
    http_status = 502


class Cancelled(PipelineError):
    code = "CANCELLED"
    http_status = 499


class NotFound(PipelineError):
    code = "NOT_FOUND"
    http_status = 404


class ReviewFailed(PipelineError):
    code = "REVIEW_FAILED"
    http_status = 422
