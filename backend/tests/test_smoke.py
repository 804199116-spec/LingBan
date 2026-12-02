"""第一阶段验收测试。

全部跑在内存 SQLite 上，不会碰真实的 data/lingban.db。
覆盖：建表、增查完、用户隔离、幂等、参数校验、MCP 协议（initialize / tools-list / tools-call）。

运行（在 backend 目录下）：
    .\\.venv\\Scripts\\python.exe -m pytest tests -q -p no:cacheprovider
"""

import asyncio
import json
import sqlite3
from contextlib import contextmanager

import pytest

import database.init_db as init_db_module
import services.task_service as task_service
from database.models import TaskCreate


@pytest.fixture()
def conn(monkeypatch):
    """内存库 + 把 task_service 的连接替换掉。"""
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute(init_db_module.SCHEMA)
    for statement in init_db_module.INDEXES:
        connection.execute(statement)

    @contextmanager
    def fake_get_connection():
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise

    monkeypatch.setattr(task_service, "get_connection", fake_get_connection)
    yield connection
    connection.close()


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
    result = task_service.add_task(make_payload())

    assert result["ok"] is True
    row = conn.execute(
        "SELECT * FROM tasks WHERE task_id = ?", (result["task"]["task_id"],)
    ).fetchone()
    assert row is not None
    assert row["status"] == "pending"
    assert row["created_at"]
    assert row["completed_at"] is None


def test_task_id_is_unique(conn):
    first = task_service.add_task(make_payload())["task"]["task_id"]
    second = task_service.add_task(make_payload())["task"]["task_id"]
    assert first != second


def test_get_tasks_supports_three_filters(conn):
    done = task_service.add_task(make_payload(title="已完成的任务"))["task"]["task_id"]
    task_service.add_task(make_payload(title="还没做的任务"))
    task_service.complete_task("u_001", done)

    assert task_service.get_tasks("u_001", "all")["count"] == 2
    assert task_service.get_tasks("u_001", "pending")["count"] == 1
    assert task_service.get_tasks("u_001", "completed")["count"] == 1


def test_user_isolation(conn):
    task_id = task_service.add_task(make_payload(user_id="u_001"))["task"]["task_id"]

    # u_002 看不到 u_001 的任务
    assert task_service.get_tasks("u_002", "all")["count"] == 0
    # u_002 也不能完成 u_001 的任务
    with pytest.raises(ValueError):
        task_service.complete_task("u_002", task_id)


def test_complete_task_is_idempotent(conn):
    task_id = task_service.add_task(make_payload())["task"]["task_id"]

    first = task_service.complete_task("u_001", task_id)["task"]
    second = task_service.complete_task("u_001", task_id)["task"]

    assert first["status"] == "completed"
    assert second["status"] == "completed"
    assert first["completed_at"] == second["completed_at"]


def test_complete_unknown_task_raises(conn):
    with pytest.raises(ValueError):
        task_service.complete_task("u_001", "task_not_exists")


# ---------------------------------------------------------------- 参数校验


@pytest.mark.parametrize(
    "field,value",
    [
        ("priority", "P9"),  # 非法优先级
        ("estimated_minutes", 0),  # 必须大于 0
        ("estimated_minutes", -30),
        ("deadline", "2026-12-03T15:00:00"),  # 没有时区
        ("deadline", "明天下午三点"),  # 根本不是 ISO 8601
        ("title", "   "),  # 空白标题
        ("user_id", ""),  # 空 user_id
    ],
)
def test_validation_rejects_bad_input(field, value):
    with pytest.raises(ValueError):
        make_payload(**{field: value})


def test_deadline_with_timezone_is_kept():
    payload = make_payload(deadline="2026-12-03T15:00:00+08:00")
    assert payload.deadline == "2026-12-03T15:00:00+08:00"


# ---------------------------------------------------------------- MCP 协议


def test_mcp_initialize_tools_list_and_call(conn):
    from mcp.shared.memory import create_connected_server_and_client_session

    from server.mcp_server import mcp

    async def scenario():
        async with create_connected_server_and_client_session(
            mcp._mcp_server
        ) as session:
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

    names = sorted(tool.name for tool in tools_result.tools)
    assert names == ["add_task", "complete_task", "get_tasks"]

    add_task_schema = next(
        tool for tool in tools_result.tools if tool.name == "add_task"
    ).inputSchema
    assert add_task_schema["properties"]["priority"]["enum"] == ["P0", "P1", "P2"]

    assert call_result.isError is False
    payload = json.loads(call_result.content[0].text)
    assert payload["ok"] is True
    assert payload["task"]["status"] == "pending"
