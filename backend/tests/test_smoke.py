"""第一阶段功能回归 + 统一返回格式 + MCP 协议测试。

运行：
    .\\.venv\\Scripts\\python.exe -m pytest tests -q -s -p no:cacheprovider
"""

import asyncio
import json

import pytest

import services.task_service as task_service
from database.models import TaskCreate, TaskUpdate

# ---------------------------------------------------------------- 工具函数


def make_payload(**overrides) -> TaskCreate:
    data = {
        "user_id": "u_001",
        "title": "交实验报告",
        "description": "周三之前交给老师",
        "priority": "P1",
    }
    data.update(overrides)
    return TaskCreate(**data)


# ---------------------------------------------------------------- 数据库 / 三工具


def test_add_task_writes_real_row(conn):
    task = task_service.add_task(make_payload())

    assert task["status"] == "pending"
    assert task["created_at"]
    assert task["completed_at"] is None

    row = conn.execute("SELECT * FROM tasks WHERE task_id = ?", (task["task_id"],)).fetchone()
    assert row is not None
    assert row["title"] == "交实验报告"


def test_task_id_is_unique(conn):
    first = task_service.add_task(make_payload())["task_id"]
    second = task_service.add_task(make_payload())["task_id"]
    assert first != second


def test_get_tasks_supports_three_filters(conn):
    done = task_service.add_task(make_payload(title="已完成的任务"))["task_id"]
    task_service.add_task(make_payload(title="还没做的任务"))
    task_service.complete_task("u_001", done)

    assert task_service.get_tasks("u_001", "all")["count"] == 2
    assert task_service.get_tasks("u_001", "pending")["count"] == 1
    assert task_service.get_tasks("u_001", "completed")["count"] == 1


def test_user_isolation(conn):
    task_id = task_service.add_task(make_payload(user_id="u_001"))["task_id"]

    assert task_service.get_tasks("u_002", "all")["count"] == 0
    with pytest.raises(Exception):
        task_service.complete_task("u_002", task_id)


def test_complete_task_is_idempotent(conn):
    task_id = task_service.add_task(make_payload())["task_id"]
    first = task_service.complete_task("u_001", task_id)
    second = task_service.complete_task("u_001", task_id)
    assert first["status"] == "completed"
    assert second["status"] == "completed"
    assert first["completed_at"] == second["completed_at"]


def test_update_task_is_partial_and_can_clear_optional_fields(conn):
    task_id = task_service.add_task(make_payload(
        deadline="2026-12-15T15:00:00+08:00", estimated_minutes=45
    ))["task_id"]
    updated = task_service.update_task(
        "u_001", task_id,
        TaskUpdate(title="更新后的标题", deadline=None, estimated_minutes=None),
    )
    assert updated["title"] == "更新后的标题"
    assert updated["priority"] == "P1"
    assert updated["description"] == "周三之前交给老师"
    assert updated["deadline"] is None
    assert updated["estimated_minutes"] is None


def test_update_task_rejects_empty_changes_and_other_users(conn):
    task_id = task_service.add_task(make_payload())["task_id"]
    with pytest.raises(ValueError):
        task_service.update_task("u_001", task_id, TaskUpdate())
    with pytest.raises(Exception):
        task_service.update_task("u_002", task_id, TaskUpdate(title="越权修改"))
    assert task_service.get_tasks("u_001")["tasks"][0]["title"] == "交实验报告"


def test_delete_task_is_user_scoped(conn):
    task_id = task_service.add_task(make_payload())["task_id"]
    with pytest.raises(Exception):
        task_service.delete_task("u_002", task_id)
    assert task_service.get_tasks("u_001")["count"] == 1
    assert task_service.delete_task("u_001", task_id) == {
        "task_id": task_id, "deleted": True
    }
    assert task_service.get_tasks("u_001")["count"] == 0


def test_restore_task_reopens_completed_task(conn):
    task_id = task_service.add_task(make_payload())["task_id"]
    task_service.complete_task("u_001", task_id)
    restored = task_service.restore_task("u_001", task_id)
    assert restored["status"] == "pending"
    assert restored["completed_at"] is None


# ---------------------------------------------------------------- 参数校验


@pytest.mark.parametrize(
    "field,value",
    [
        ("priority", "P9"),
        ("estimated_minutes", 0),
        ("estimated_minutes", -30),
        ("deadline", "2026-12-03T15:00:00"),
        ("deadline", "明天下午三点"),
        ("title", "   "),
        ("user_id", ""),
    ],
)
def test_validation_rejects_bad_input(field, value):
    with pytest.raises(ValueError):
        make_payload(**{field: value})


def test_deadline_with_timezone_is_kept():
    assert make_payload(deadline="2026-12-03T15:00:00+08:00").deadline == (
        "2026-12-03T15:00:00+08:00"
    )


# ---------------------------------------------------------------- 统一返回格式


def test_envelope_success_shape():
    from services.response import ok

    payload = ok({"x": 1}, "操作成功")
    assert payload == {
        "success": True,
        "data": {"x": 1},
        "message": "操作成功",
        "error_code": None,
    }


def test_envelope_not_found(conn):
    from services.response import safe

    result = safe(lambda: task_service.complete_task("u_001", "task_missing"))
    assert result["success"] is False
    assert result["error_code"] == "NOT_FOUND"


def test_envelope_invalid_argument(conn):
    from services.response import safe

    result = safe(lambda: task_service.add_task(make_payload(priority="P9")))
    assert result["success"] is False
    assert result["error_code"] == "INVALID_ARGUMENT"


def test_envelope_hides_internal_details():
    from services.response import INTERNAL_ERROR, safe

    def boom():
        raise RuntimeError("password=secret-token-123 stacktrace here")

    result = safe(boom)
    assert result["success"] is False
    assert result["error_code"] == INTERNAL_ERROR
    assert "secret-token-123" not in result["message"]
    assert "Traceback" not in result["message"]


# ---------------------------------------------------------------- MCP 协议


EXPECTED_TOOLS = {
    # 任务（第一阶段，名称必须保持不变）
    "add_task",
    "get_tasks",
    "complete_task",
    "update_task",
    "delete_task",
    "restore_task",
    # 记忆
    "save_memory",
    "search_memory",
    "update_memory",
    "delete_memory",
    # 画像
    "get_user_profile",
    "update_user_profile",
    "delete_user_profile",
    # 情绪
    "save_emotion_state",
    "get_recent_emotion",
    "clear_emotion_state",
}


def test_mcp_initialize_and_tools_list(conn):
    from mcp.shared.memory import create_connected_server_and_client_session

    from server.mcp_server import mcp

    async def scenario():
        async with create_connected_server_and_client_session(mcp._mcp_server) as session:
            init_result = await session.initialize()
            tools_result = await session.list_tools()
            call_result = await session.call_tool(
                "add_task",
                {
                    "user_id": "u_001",
                    "title": "通过 MCP 创建的任务",
                    "description": "",
                    "priority": "P0",
                    "deadline": "2026-12-03T15:00:00+08:00",
                    "estimated_minutes": 30,
                },
            )
            return init_result, tools_result, call_result

    init_result, tools_result, call_result = asyncio.run(scenario())

    assert init_result.serverInfo.name == "LingBan"

    names = {tool.name for tool in tools_result.tools}
    assert EXPECTED_TOOLS <= names, f"缺少工具: {EXPECTED_TOOLS - names}"

    add_task_schema = next(
        tool for tool in tools_result.tools if tool.name == "add_task"
    ).inputSchema
    assert add_task_schema["properties"]["priority"]["enum"] == ["P0", "P1", "P2"]

    assert call_result.isError is False
    payload = json.loads(call_result.content[0].text)
    assert payload["success"] is True
    assert payload["data"]["task"]["status"] == "pending"


def test_mcp_task_mutation_tools_work(conn):
    from mcp.shared.memory import create_connected_server_and_client_session
    from server.mcp_server import mcp

    async def scenario():
        async with create_connected_server_and_client_session(mcp._mcp_server) as session:
            await session.initialize()
            created = await session.call_tool(
                "add_task", {"user_id": "u_001", "title": "MCP 更新测试"}
            )
            task_id = json.loads(created.content[0].text)["data"]["task"]["task_id"]
            updated = await session.call_tool(
                "update_task",
                {"user_id": "u_001", "task_id": task_id,
                 "changes": {"title": "MCP 更新后"}},
            )
            completed = await session.call_tool(
                "complete_task", {"user_id": "u_001", "task_id": task_id}
            )
            restored = await session.call_tool(
                "restore_task", {"user_id": "u_001", "task_id": task_id}
            )
            deleted = await session.call_tool(
                "delete_task", {"user_id": "u_001", "task_id": task_id}
            )
            return updated, completed, restored, deleted

    updated, completed, restored, deleted = asyncio.run(scenario())
    results = [json.loads(item.content[0].text) for item in
               (updated, completed, restored, deleted)]
    assert all(item["success"] for item in results)
    assert results[0]["data"]["task"]["title"] == "MCP 更新后"
    assert results[1]["data"]["task"]["status"] == "completed"
    assert results[2]["data"]["task"]["status"] == "pending"
    assert results[2]["data"]["task"]["completed_at"] is None
    assert results[3]["data"]["deleted"] is True


def test_mcp_schema_level_error_is_structured(conn):
    """schema 校验失败（进入工具函数之前）也必须返回统一结构。"""
    from mcp.shared.memory import create_connected_server_and_client_session

    from server.mcp_server import mcp

    async def scenario():
        async with create_connected_server_and_client_session(mcp._mcp_server) as session:
            await session.initialize()
            return await session.call_tool(
                "save_emotion_state", {"user_id": "u_001", "emotion": "疲惫"}
            )

    result = asyncio.run(scenario())
    payload = json.loads(result.content[0].text)

    assert payload["success"] is False
    assert payload["error_code"] == "INVALID_ARGUMENT"
    assert payload["data"] is None


def test_mcp_business_error_is_structured(conn):
    """工具内部抛业务异常时，同样是统一结构 + NOT_FOUND。"""
    from mcp.shared.memory import create_connected_server_and_client_session

    from server.mcp_server import mcp

    async def scenario():
        async with create_connected_server_and_client_session(mcp._mcp_server) as session:
            await session.initialize()
            return await session.call_tool(
                "complete_task", {"user_id": "u_001", "task_id": "task_missing"}
            )

    result = asyncio.run(scenario())
    payload = json.loads(result.content[0].text)

    assert payload["success"] is False
    assert payload["error_code"] == "NOT_FOUND"
