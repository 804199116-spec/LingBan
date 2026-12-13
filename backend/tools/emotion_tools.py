"""情绪状态 MCP 工具：save_emotion_state / get_recent_emotion / clear_emotion_state。

情绪是**短期状态**：会被自动过期和数量上限清理，不会变成固定人格标签。
情绪识别由 AgentArts 的大模型完成，后端只负责可靠存取。
"""

from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from database.models import EmotionCreate, EmotionType
from services import emotion_service
from services.response import ok, safe


def register_tools(mcp: FastMCP) -> None:

    @mcp.tool(
        name="save_emotion_state",
        description=(
            "保存一次情绪分析结果（短期状态）。情绪类别只能用约定枚举，"
            "例如 tired，不要写成「疲惫」这种中文，避免前后端不一致。"
        ),
    )
    def save_emotion_state(
        user_id: Annotated[str, Field(min_length=1, description="用户 ID")],
        emotion: Annotated[
            EmotionType,
            Field(description="joy/sadness/anxiety/anger/tired/calm/uncertain"),
        ],
        intensity: Annotated[
            float | None, Field(ge=0, le=1, description="强度 0~1，可选")
        ] = None,
        confidence: Annotated[
            float | None, Field(ge=0, le=1, description="模型置信度 0~1，可选")
        ] = None,
        user_need: Annotated[
            str | None,
            Field(
                max_length=200,
                description="emotional_support/problem_solving/listening/celebration",
            ),
        ] = None,
        expires_at: Annotated[
            str | None,
            Field(description="过期时间（ISO 8601 带时区），不传则不过期"),
        ] = None,
    ) -> dict:
        """保存情绪状态。"""
        return safe(
            lambda: ok(
                emotion_service.save(
                    EmotionCreate(
                        user_id=user_id,
                        emotion=emotion,
                        intensity=intensity,
                        confidence=confidence,
                        user_need=user_need,
                        expires_at=expires_at,
                    )
                ),
                "情绪状态已保存",
            )
        )

    @mcp.tool(
        name="get_recent_emotion",
        description=(
            "获取用户最近的情绪状态（默认 5 条，按时间倒序），"
            "同时返回 current 作为当前状态。不会返回已过期的记录。"
        ),
    )
    def get_recent_emotion(
        user_id: Annotated[str, Field(min_length=1, description="用户 ID")],
        limit: Annotated[int, Field(ge=1, le=20, description="返回条数，默认 5")] = 5,
    ) -> dict:
        """查询最近情绪。"""
        return safe(lambda: ok(emotion_service.recent(user_id, limit)))

    @mcp.tool(
        name="clear_emotion_state",
        description="清除该用户的短期情绪记录。仅当用户明确要求清除时调用。",
    )
    def clear_emotion_state(
        user_id: Annotated[str, Field(min_length=1, description="用户 ID")],
    ) -> dict:
        """清除情绪记录。"""
        return safe(lambda: ok(emotion_service.clear(user_id), "情绪记录已清除"))
