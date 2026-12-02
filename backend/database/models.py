"""Pydantic 数据模型：参数校验的唯一入口。

这里定义的类型（Priority / StatusFilter）同时会被 MCP 的 tools/list 复用，
所以在平台上看到的是 enum 而不是任意字符串。
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Priority = Literal["P0", "P1", "P2"]
TaskStatus = Literal["pending", "completed"]
StatusFilter = Literal["pending", "completed", "all"]


def normalize_deadline(value: str | None) -> str | None:
    """校验 deadline：必须是 ISO 8601 且带时区，统一转成带偏移量的字符串。"""
    if value is None:
        return None

    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(
            f"deadline 必须是 ISO 8601 格式，例如 2026-12-03T15:00:00+08:00，收到: {value!r}"
        ) from exc

    if parsed.tzinfo is None:
        raise ValueError("deadline 必须包含时区，例如 2026-12-03T15:00:00+08:00")

    return parsed.isoformat()


class TaskCreate(BaseModel):
    """add_task 的入参。"""

    user_id: str = Field(min_length=1, description="用户 ID")
    title: str = Field(min_length=1, description="任务标题")
    description: str = Field(default="", description="任务描述，允许为空")
    priority: Priority = Field(default="P1", description="优先级：P0/P1/P2")
    deadline: str | None = Field(
        default=None, description="ISO 8601 时间，必须包含时区"
    )
    estimated_minutes: int | None = Field(
        default=None, gt=0, description="预计耗时（分钟），必须大于 0"
    )

    @field_validator("user_id", "title")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("不能是空白字符串")
        return stripped

    @field_validator("deadline")
    @classmethod
    def _check_deadline(cls, value: str | None) -> str | None:
        return normalize_deadline(value)


class TaskOut(BaseModel):
    """tasks 表一行的形状，用于文档和后续前端联调。"""

    task_id: str
    user_id: str
    title: str
    description: str
    priority: str
    deadline: str | None
    estimated_minutes: int | None
    status: str
    created_at: str
    completed_at: str | None
