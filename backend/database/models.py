"""Pydantic 数据模型：参数校验的唯一入口。

这里定义的类型（Priority / MemoryType / EmotionType 等）会被 MCP 的 tools/list 复用，
所以在平台上看到的是 enum 而不是任意字符串。
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

# ---------------------------------------------------------------- 枚举与常量

Priority = Literal["P0", "P1", "P2"]
TaskStatus = Literal["pending", "completed"]
StatusFilter = Literal["pending", "completed", "all"]

#: 记忆类型：摘要 / 语义事实 / 偏好 / 具体经历
MemoryType = Literal["summary", "semantic", "preference", "episodic"]

#: 情绪类别（与 AgentArts 侧约定的一致枚举，避免"疲惫"和 tired 混用）
EmotionType = Literal[
    "joy", "sadness", "anxiety", "anger", "tired", "calm", "uncertain"
]

MAX_CONTENT_LENGTH = 2000
MAX_LIST_ITEMS = 20


# ---------------------------------------------------------------- 通用校验


def normalize_timestamp(value: str | None, field: str = "时间") -> str | None:
    """ISO 8601 且必须带时区，统一转成带偏移量的字符串。"""
    if value is None:
        return None

    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(
            f"{field} 必须是 ISO 8601 格式，例如 2026-12-03T15:00:00+08:00，收到: {value!r}"
        ) from exc

    if parsed.tzinfo is None:
        raise ValueError(f"{field} 必须包含时区，例如 2026-12-03T15:00:00+08:00")

    return parsed.isoformat()


def normalize_deadline(value: str | None) -> str | None:
    return normalize_timestamp(value, "deadline")


def _require_text(value: str, field: str = "字段") -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{field}不能是空白字符串")
    return stripped


# ---------------------------------------------------------------- 任务


class TaskCreate(BaseModel):
    """add_task 的入参。"""

    user_id: str = Field(min_length=1, description="用户 ID")
    title: str = Field(min_length=1, description="任务标题")
    description: str = Field(default="", description="任务描述，允许为空")
    priority: Priority = Field(default="P1", description="优先级：P0/P1/P2")
    deadline: str | None = Field(default=None, description="ISO 8601 时间，必须包含时区")
    estimated_minutes: int | None = Field(
        default=None, gt=0, description="预计耗时（分钟），必须大于 0"
    )

    @field_validator("user_id", "title")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        return _require_text(value, "标题")

    @field_validator("deadline")
    @classmethod
    def _check_deadline(cls, value: str | None) -> str | None:
        return normalize_deadline(value)


class TaskUpdate(BaseModel):
    """update_task 的局部更新入参；未提供字段保持原值，显式 null 可清空可选字段。"""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, description="新标题，不能为 null")
    description: str | None = Field(default=None, max_length=2000, description="新描述；null 表示清空")
    priority: Priority | None = Field(default=None, description="新优先级：P0/P1/P2")
    deadline: str | None = Field(default=None, description="新截止时间；null 表示清空，非 null 必须为带时区 ISO 8601")
    estimated_minutes: int | None = Field(default=None, gt=0, description="新预计耗时；null 表示清空")

    @field_validator("title")
    @classmethod
    def _check_title(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("title 不能为 null")
        return _require_text(value, "标题")

    @field_validator("description")
    @classmethod
    def _check_description(cls, value: str | None) -> str:
        return "" if value is None else value.strip()

    @field_validator("priority")
    @classmethod
    def _check_priority(cls, value: Priority | None) -> Priority:
        if value is None:
            raise ValueError("priority 不能为 null")
        return value

    @field_validator("deadline")
    @classmethod
    def _check_deadline(cls, value: str | None) -> str | None:
        return normalize_deadline(value)

    def changes(self) -> dict:
        """只返回调用方显式传入的字段，保留用于清空的 null。"""
        return self.model_dump(exclude_unset=True)


class TaskOut(BaseModel):
    """tasks 表一行的形状。"""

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


# ---------------------------------------------------------------- 长期记忆


class MemoryCreate(BaseModel):
    """save_memory 的入参。"""

    user_id: str = Field(min_length=1, description="用户 ID")
    content: str = Field(
        min_length=1,
        max_length=MAX_CONTENT_LENGTH,
        description="记忆内容，尽量是单条、明确的事实或经历",
    )
    memory_type: MemoryType = Field(
        default="episodic", description="summary/semantic/preference/episodic"
    )
    importance: float = Field(default=0.5, ge=0, le=1, description="重要度 0~1")
    source: str = Field(default="conversation", max_length=100, description="来源")
    expires_at: str | None = Field(
        default=None, description="过期时间（ISO 8601 带时区），短期记忆可设置"
    )

    @field_validator("user_id")
    @classmethod
    def _check_user(cls, value: str) -> str:
        return _require_text(value, "user_id")

    @field_validator("content")
    @classmethod
    def _check_content(cls, value: str) -> str:
        return _require_text(value, "记忆内容")

    @field_validator("expires_at")
    @classmethod
    def _check_expires(cls, value: str | None) -> str | None:
        return normalize_timestamp(value, "expires_at")


class MemoryUpdate(BaseModel):
    """update_memory 的入参：局部更新，未提供的字段保持原值。"""

    content: str | None = Field(default=None, max_length=MAX_CONTENT_LENGTH)
    memory_type: MemoryType | None = None
    importance: float | None = Field(default=None, ge=0, le=1)
    source: str | None = Field(default=None, max_length=100)
    expires_at: str | None = Field(default=None, description="ISO 8601 带时区")

    @field_validator("content", "source")
    @classmethod
    def _check_text(cls, value: str | None) -> str | None:
        return None if value is None else _require_text(value)

    @field_validator("expires_at")
    @classmethod
    def _check_expires(cls, value: str | None) -> str | None:
        return normalize_timestamp(value, "expires_at")

    def changes(self) -> dict:
        """只返回调用方真正显式传入的字段。"""
        return self.model_dump(exclude_unset=True, exclude_none=True)


# ---------------------------------------------------------------- 用户画像


class ProfileUpdate(BaseModel):
    """update_user_profile 的入参：局部更新。"""

    user_segment: str | None = Field(
        default=None, max_length=80, description="用户群体，例如学生、教师、职场人士；只记录用户明确提供的信息"
    )
    role: str | None = Field(
        default=None, max_length=120, description="具体身份或岗位，例如计算机专业学生、软件工程师"
    )
    knowledge_level: str | None = Field(
        default=None, max_length=160, description="相关领域的知识水平，例如 C++ 初学者；应按领域描述"
    )
    learning_work: str | None = Field(
        default=None, max_length=500, description="当前学习方向、项目目标"
    )
    interests: list[str] | None = Field(
        default=None, description="用户主动表达的兴趣，字符串数组"
    )
    interaction_preferences: str | None = Field(
        default=None, max_length=500, description="偏好，例如喜欢分步骤解释"
    )
    goals: str | None = Field(default=None, max_length=500, description="用户当前目标")

    @field_validator(
        "user_segment", "role", "knowledge_level",
        "learning_work", "interaction_preferences", "goals"
    )
    @classmethod
    def _check_text(cls, value: str | None) -> str | None:
        return None if value is None else _require_text(value)

    @field_validator("interests")
    @classmethod
    def _check_interests(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        cleaned = [_require_text(item, "兴趣项") for item in value if item and item.strip()]
        if len(cleaned) > MAX_LIST_ITEMS:
            raise ValueError(f"interests 最多 {MAX_LIST_ITEMS} 项")
        # 去重但保持顺序
        return list(dict.fromkeys(cleaned))

    def changes(self) -> dict:
        return self.model_dump(exclude_unset=True, exclude_none=True)


# ---------------------------------------------------------------- 情绪状态


class EmotionCreate(BaseModel):
    """save_emotion_state 的入参。"""

    user_id: str = Field(min_length=1, description="用户 ID")
    emotion: EmotionType = Field(
        description="joy/sadness/anxiety/anger/tired/calm/uncertain"
    )
    intensity: float | None = Field(default=None, ge=0, le=1, description="强度 0~1")
    confidence: float | None = Field(
        default=None, ge=0, le=1, description="模型置信度 0~1"
    )
    user_need: str | None = Field(
        default=None,
        max_length=200,
        description="emotional_support/problem_solving/listening/celebration",
    )
    expires_at: str | None = Field(
        default=None, description="过期时间（ISO 8601 带时区），短期状态可设置"
    )

    @field_validator("user_id")
    @classmethod
    def _check_user(cls, value: str) -> str:
        return _require_text(value, "user_id")

    @field_validator("expires_at")
    @classmethod
    def _check_expires(cls, value: str | None) -> str | None:
        return normalize_timestamp(value, "expires_at")
