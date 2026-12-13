"""统一返回结构与错误处理。

第二阶段要求所有工具返回同一种可识别的结构：

    成功：{"success": true,  "data": {...}, "message": "操作成功", "error_code": null}
    失败：{"success": false, "data": null,  "message": "...", "error_code": "NOT_FOUND"}

约定：
- services 层返回**纯数据**并抛 AppError；
- tools 层用 ok() / safe() 包成统一结构；
- 任何异常都不会把堆栈、SQL 或密钥返回给调用方。
"""

import logging
from typing import Any, Callable

logger = logging.getLogger("lingban")

# 对外稳定的错误码，前端和 AgentArts 只依赖这几个值
INVALID_ARGUMENT = "INVALID_ARGUMENT"
UNAUTHORIZED = "UNAUTHORIZED"
NOT_FOUND = "NOT_FOUND"
CONFLICT = "CONFLICT"
INTERNAL_ERROR = "INTERNAL_ERROR"

_ERROR_MESSAGES = {
    INVALID_ARGUMENT: "参数不合法",
    UNAUTHORIZED: "未授权",
    NOT_FOUND: "资源不存在",
    CONFLICT: "资源冲突",
    INTERNAL_ERROR: "服务内部错误",
}


class AppError(Exception):
    """业务异常：携带对外错误码和可读信息。"""

    def __init__(self, error_code: str, message: str):
        super().__init__(message)
        self.error_code = error_code if error_code in _ERROR_MESSAGES else INTERNAL_ERROR
        self.message = message


def invalid_argument(message: str) -> AppError:
    return AppError(INVALID_ARGUMENT, message)


def not_found(message: str = "记录不存在，或者不属于该用户") -> AppError:
    return AppError(NOT_FOUND, message)


def _clean(text: str, limit: int = 300) -> str:
    """把 Pydantic 的多行报错压成一行，并去掉官方文档链接。"""
    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip() and "pydantic.dev" not in line
    ]
    return "; ".join(lines)[:limit]


def ok(data: Any = None, message: str = "操作成功") -> dict:
    return {
        "success": True,
        "data": {} if data is None else data,
        "message": message,
        "error_code": None,
    }


def fail(error_code: str, message: str, data: Any = None) -> dict:
    return {
        "success": False,
        "data": data,
        "message": message,
        "error_code": error_code,
    }


def safe(action: Callable[[], dict]) -> dict:
    """执行 action，把所有异常翻译成统一失败结构。"""
    try:
        return action()
    except Exception as exc:  # noqa: BLE001 - 统一在这里翻译
        return envelope_for(exc)


def envelope_for(exc: BaseException) -> dict:
    """把任意异常翻译成统一失败结构。

    被 MCP 层（schema 校验在进入工具函数之前发生）和工具层共用，
    保证"任何失败"都是同一个形状。
    """
    # FastMCP 会把工具内异常包一层 ToolError，真正的原因在 __cause__ 上
    cause = getattr(exc, "__cause__", None)
    if type(exc).__name__ == "ToolError" and cause is not None:
        return envelope_for(cause)

    if isinstance(exc, AppError):
        return fail(exc.error_code, exc.message)
    if isinstance(exc, ValueError):
        # pydantic.ValidationError 也继承自 ValueError
        return fail(INVALID_ARGUMENT, _clean(str(exc)))

    logger.exception("工具执行出现未预期异常", exc_info=exc)
    return fail(INTERNAL_ERROR, "服务内部错误，请稍后重试")
