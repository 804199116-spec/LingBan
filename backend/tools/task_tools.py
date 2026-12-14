"""六个任务 MCP 工具。

工具名与语义保持不变（add_task / get_tasks / complete_task），
只是返回值统一成 {success, data, message, error_code}。
"""

from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from database.models import Priority, StatusFilter, TaskCreate, TaskUpdate
from services import task_service
from services.response import ok, safe


def register_tools(mcp: FastMCP) -> None:

    @mcp.tool(
        name="add_task",
        description="创建一个任务并写入 SQLite 数据库，返回真实的 task_id。",
    )
    def add_task(
        user_id: Annotated[str, Field(min_length=1, description="用户 ID")],
        title: Annotated[str, Field(min_length=1, description="任务标题")],
        description: Annotated[str, Field(description="任务描述，允许为空")] = "",
        priority: Annotated[Priority, Field(description="优先级：P0/P1/P2")] = "P1",
        deadline: Annotated[
            str | None, Field(description="ISO 8601 时间，必须包含时区")
        ] = None,
        estimated_minutes: Annotated[
            int | None, Field(gt=0, description="预计耗时（分钟），必须大于 0")
        ] = None,
    ) -> dict:
        """创建任务。"""
        return safe(
            lambda: ok(
                {
                    "task": task_service.add_task(
                        TaskCreate(
                            user_id=user_id,
                            title=title,
                            description=description,
                            priority=priority,
                            deadline=deadline,
                            estimated_minutes=estimated_minutes,
                        )
                    )
                },
                "任务创建成功",
            )
        )

    @mcp.tool(
        name="get_tasks",
        description="查询当前用户的任务，可按 pending/completed/all 过滤。",
    )
    def get_tasks(
        user_id: Annotated[str, Field(min_length=1, description="用户 ID")],
        status: Annotated[
            StatusFilter, Field(description="pending/completed/all，默认 all")
        ] = "all",
    ) -> dict:
        """查询任务，只会返回该 user_id 自己的任务。"""
        return safe(lambda: ok(task_service.get_tasks(user_id, status)))

    @mcp.tool(
        name="complete_task",
        description="把任务标记为已完成并记录完成时间；重复调用是幂等成功的。",
    )
    def complete_task(
        user_id: Annotated[str, Field(min_length=1, description="用户 ID")],
        task_id: Annotated[str, Field(min_length=1, description="任务 ID")],
    ) -> dict:
        """完成任务。不能完成其他用户的任务。"""
        return safe(
            lambda: ok(
                {"task": task_service.complete_task(user_id, task_id)},
                "任务已完成",
            )
        )


    @mcp.tool(
        name="update_task",
        description="局部更新当前用户的任务。changes 仅传需要修改的字段；deadline 或 estimated_minutes 显式传 null 可清空。",
    )
    def update_task(
        user_id: Annotated[str, Field(min_length=1, description="用户 ID")],
        task_id: Annotated[str, Field(min_length=1, description="任务 ID")],
        changes: Annotated[
            dict[str, str | int | None],
            Field(description="需要更新的字段对象：title、description、priority、deadline、estimated_minutes；只传要改的字段"),
        ],
    ) -> dict:
        """局部更新任务，不允许跨用户修改。"""
        return safe(
            lambda: ok(
                {"task": task_service.update_task(
                    user_id, task_id, TaskUpdate.model_validate(changes)
                )},
                "任务更新成功",
            )
        )

    @mcp.tool(
        name="delete_task",
        description="永久删除当前用户指定任务。删除不可撤销；必须确认用户明确要求删除。",
    )
    def delete_task(
        user_id: Annotated[str, Field(min_length=1, description="用户 ID")],
        task_id: Annotated[str, Field(min_length=1, description="任务 ID")],
    ) -> dict:
        """永久删除任务，不能删除其他用户的任务。"""
        return safe(
            lambda: ok(task_service.delete_task(user_id, task_id), "任务已删除")
        )

    @mcp.tool(
        name="restore_task",
        description="将当前用户已完成的任务恢复为待完成，清空 completed_at。",
    )
    def restore_task(
        user_id: Annotated[str, Field(min_length=1, description="用户 ID")],
        task_id: Annotated[str, Field(min_length=1, description="任务 ID")],
    ) -> dict:
        """恢复任务为待完成状态。"""
        return safe(
            lambda: ok(
                {"task": task_service.restore_task(user_id, task_id)},
                "任务已恢复为待完成",
            )
        )
