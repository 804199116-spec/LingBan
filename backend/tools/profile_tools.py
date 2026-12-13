"""用户画像 MCP 工具：get_user_profile / update_user_profile / delete_user_profile。

画像是从多条信息归纳出的**当前状态**，所以更新一律是局部更新：
只覆盖调用方显式传入的字段，未提交的字段原样保留。
"""

from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from database.models import ProfileUpdate
from services import profile_service
from services.response import ok, safe


def register_tools(mcp: FastMCP) -> None:

    @mcp.tool(
        name="get_user_profile",
        description=(
            "读取用户画像。新会话开始时先调用它了解用户。"
            "没有画像时返回 exists=false 和空结构，不是错误。"
        ),
    )
    def get_user_profile(
        user_id: Annotated[str, Field(min_length=1, description="用户 ID")],
    ) -> dict:
        """读取画像。"""
        return safe(lambda: ok(profile_service.get(user_id)))

    @mcp.tool(
        name="update_user_profile",
        description=(
            "更新用户画像，只提交需要修改的字段（局部更新）。"
            "例如只传 interests，则 learning_work、goals 等保持原值。"
        ),
    )
    def update_user_profile(
        user_id: Annotated[str, Field(min_length=1, description="用户 ID")],
        learning_work: Annotated[
            str | None, Field(max_length=500, description="当前学习方向、项目目标")
        ] = None,
        interests: Annotated[
            list[str] | None, Field(description="兴趣，字符串数组，最多 20 项")
        ] = None,
        interaction_preferences: Annotated[
            str | None, Field(max_length=500, description="偏好，例如喜欢分步骤解释")
        ] = None,
        goals: Annotated[
            str | None, Field(max_length=500, description="用户当前目标")
        ] = None,
        source: Annotated[
            str, Field(max_length=100, description="信息来源：conversation / user_explicit")
        ] = "conversation",
    ) -> dict:
        """更新画像（局部更新）。"""
        return safe(
            lambda: ok(
                profile_service.update(
                    user_id,
                    ProfileUpdate(
                        learning_work=learning_work,
                        interests=interests,
                        interaction_preferences=interaction_preferences,
                        goals=goals,
                    ),
                    source=source,
                ),
                "画像已更新",
            )
        )

    @mcp.tool(
        name="delete_user_profile",
        description="删除用户的整份画像。仅当用户明确要求清除时调用。",
    )
    def delete_user_profile(
        user_id: Annotated[str, Field(min_length=1, description="用户 ID")],
    ) -> dict:
        """删除画像。"""
        return safe(lambda: ok(profile_service.delete(user_id), "画像已删除"))
