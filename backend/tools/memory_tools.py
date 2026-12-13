"""长期记忆 MCP 工具：save_memory / search_memory / update_memory / delete_memory。

检索能力边界：**关键词匹配**，不是语义/向量检索。工具描述里写清楚，避免 AgentArts
把"记忆里没有"误解成"用户没说过"。
"""

from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from database.models import MemoryCreate, MemoryType, MemoryUpdate
from services import memory_service
from services.response import ok, safe


def register_tools(mcp: FastMCP) -> None:

    @mcp.tool(
        name="save_memory",
        description=(
            "保存一条值得长期记住的信息（事实、经历、偏好或摘要），返回 memory_id。"
            "不要保存整段聊天原文，只保存 AgentArts 提炼后的单条明确内容。"
        ),
    )
    def save_memory(
        user_id: Annotated[str, Field(min_length=1, description="用户 ID")],
        content: Annotated[
            str, Field(min_length=1, max_length=2000, description="记忆内容，单条明确的事实或经历")
        ],
        memory_type: Annotated[
            MemoryType,
            Field(description="summary/semantic/preference/episodic，默认 episodic"),
        ] = "episodic",
        importance: Annotated[
            float, Field(ge=0, le=1, description="重要度 0~1，由模型判断")
        ] = 0.5,
        source: Annotated[str, Field(max_length=100, description="来源，如 conversation")] = "conversation",
        expires_at: Annotated[
            str | None, Field(description="过期时间（ISO 8601 带时区），短期记忆可设置")
        ] = None,
    ) -> dict:
        """保存记忆。"""
        return safe(
            lambda: ok(
                {"memory": memory_service.save(
                    MemoryCreate(
                        user_id=user_id,
                        content=content,
                        memory_type=memory_type,
                        importance=importance,
                        source=source,
                        expires_at=expires_at,
                    )
                )["memory"]},
                "记忆已保存",
            )
        )

    @mcp.tool(
        name="search_memory",
        description=(
            "按关键词检索该用户自己的记忆，返回内容、类型、时间与相关性。"
            "注意：当前只做关键词匹配，不是语义检索；查不到不代表用户没提过。"
        ),
    )
    def search_memory(
        user_id: Annotated[str, Field(min_length=1, description="用户 ID")],
        query: Annotated[
            str | None, Field(description="关键词，多个词用空格分隔；不传则按重要度和时间返回")
        ] = None,
        memory_type: Annotated[
            MemoryType | None, Field(description="只看某一类记忆，可选")
        ] = None,
        limit: Annotated[int, Field(ge=1, le=50, description="返回条数上限，默认 5")] = 5,
    ) -> dict:
        """检索记忆，只会返回该 user_id 自己的记录。"""
        return safe(
            lambda: ok(
                memory_service.search(
                    user_id=user_id,
                    query=query,
                    memory_type=memory_type,
                    limit=limit,
                )
            )
        )

    @mcp.tool(
        name="update_memory",
        description=(
            "修改该用户自己的一条记忆（局部更新，未提供的字段保持原值）。"
            "记忆不存在或不属于该用户时返回 NOT_FOUND。"
        ),
    )
    def update_memory(
        user_id: Annotated[str, Field(min_length=1, description="用户 ID")],
        memory_id: Annotated[str, Field(min_length=1, description="记忆 ID")],
        content: Annotated[
            str | None, Field(max_length=2000, description="新的记忆内容")
        ] = None,
        memory_type: Annotated[MemoryType | None, Field(description="新的记忆类型")] = None,
        importance: Annotated[
            float | None, Field(ge=0, le=1, description="新的重要度 0~1")
        ] = None,
        source: Annotated[str | None, Field(max_length=100, description="新的来源")] = None,
        expires_at: Annotated[
            str | None, Field(description="新的过期时间（ISO 8601 带时区）")
        ] = None,
    ) -> dict:
        """更新记忆。"""
        return safe(
            lambda: ok(
                memory_service.update(
                    user_id,
                    memory_id,
                    MemoryUpdate(
                        content=content,
                        memory_type=memory_type,
                        importance=importance,
                        source=source,
                        expires_at=expires_at,
                    ),
                )
            )
        )

    @mcp.tool(
        name="delete_memory",
        description="删除该用户指定的一条记忆。用户有权随时清除自己的记忆。",
    )
    def delete_memory(
        user_id: Annotated[str, Field(min_length=1, description="用户 ID")],
        memory_id: Annotated[str, Field(min_length=1, description="记忆 ID")],
    ) -> dict:
        """删除记忆。"""
        return safe(lambda: ok(memory_service.delete(user_id, memory_id), "记忆已删除"))
