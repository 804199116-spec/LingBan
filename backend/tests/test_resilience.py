"""异常与降级：新增模块出错不能影响原有任务功能，也不能泄露内部细节。"""

import pytest

import services.memory_service as memory_service
import services.memory_store as memory_store
import services.task_service as task_service
from database.models import MemoryCreate, TaskCreate
from services.response import INTERNAL_ERROR, safe


class BrokenStore(memory_store.MemoryStore):
    """模拟 Memory Store 不可用。"""

    def save(self, **kwargs):
        raise RuntimeError("memory store connection timeout: host=10.0.0.9 password=hunter2")

    def search(self, **kwargs):
        raise RuntimeError("memory store unavailable")


def test_memory_failure_does_not_break_tasks(conn, monkeypatch):
    monkeypatch.setattr(memory_store, "_STORE", BrokenStore())

    with pytest.raises(RuntimeError):
        memory_service.save(MemoryCreate(user_id="u_001", content="记不住"))

    # 关键验收点：记忆服务挂了，add_task 仍然可用
    task = task_service.add_task(TaskCreate(user_id="u_001", title="记忆挂了也能建任务"))
    assert task["status"] == "pending"
    assert task_service.get_tasks("u_001")["count"] == 1


def test_memory_failure_returns_controlled_error(conn, monkeypatch):
    monkeypatch.setattr(memory_store, "_STORE", BrokenStore())

    result = safe(lambda: memory_service.save(MemoryCreate(user_id="u_001", content="x")))

    assert result["success"] is False
    assert result["error_code"] == INTERNAL_ERROR
    # 不允许把内部主机、口令、堆栈返回给调用方
    assert "10.0.0.9" not in result["message"]
    assert "hunter2" not in result["message"]
    assert "Traceback" not in result["message"]


def test_database_failure_returns_controlled_error(conn, monkeypatch):
    import database.db as db_module

    def broken_connection():
        raise RuntimeError("database is locked")

    monkeypatch.setattr(db_module, "get_connection", broken_connection)

    result = safe(lambda: task_service.add_task(TaskCreate(user_id="u_001", title="x")))

    assert result["success"] is False
    assert result["error_code"] == INTERNAL_ERROR
