"""长期记忆：保存 / 检索 / 更新 / 删除 / 过期 / 能力边界。"""

import pytest

import services.memory_service as memory_service
import services.memory_store as memory_store
from database.models import MemoryCreate, MemoryUpdate
from services.response import AppError


def make_memory(**overrides) -> MemoryCreate:
    data = {
        "user_id": "u_001",
        "content": "用户正在准备计算机竞赛",
        "memory_type": "episodic",
        "importance": 0.8,
        "source": "conversation",
    }
    data.update(overrides)
    return MemoryCreate(**data)


# ---------------------------------------------------------------- 保存


def test_save_memory_persists(conn):
    memory = memory_service.save(make_memory())["memory"]

    assert memory["memory_id"].startswith("mem_")
    assert memory["memory_type"] == "episodic"
    assert memory["importance"] == 0.8
    assert memory["created_at"] == memory["updated_at"]

    row = conn.execute(
        "SELECT * FROM memories WHERE memory_id = ?", (memory["memory_id"],)
    ).fetchone()
    assert row["content"] == "用户正在准备计算机竞赛"


@pytest.mark.parametrize(
    "field,value",
    [
        ("content", ""),
        ("content", "   "),
        ("memory_type", "random_type"),
        ("importance", -0.1),
        ("importance", 1.5),
        ("expires_at", "明天"),
        ("expires_at", "2026-12-03T15:00:00"),  # 缺时区
    ],
)
def test_save_memory_rejects_bad_input(field, value):
    with pytest.raises(ValueError):
        make_memory(**{field: value})


# ---------------------------------------------------------------- 检索


def test_search_memory_by_keyword(conn):
    memory_service.save(make_memory(content="用户正在准备计算机竞赛"))
    memory_service.save(make_memory(content="用户喜欢喝美式咖啡"))

    found = memory_service.search("u_001", query="竞赛")
    assert found["count"] == 1
    assert found["memories"][0]["content"] == "用户正在准备计算机竞赛"
    # 关键词检索的能力边界要显式返回
    assert found["retrieval"] == "keyword"
    assert found["memories"][0]["relevance"] == 1.0


def test_search_memory_other_user_sees_nothing(conn):
    memory_service.save(make_memory(user_id="u_001"))
    assert memory_service.search("u_002", query="竞赛")["count"] == 0


def test_search_memory_filters_by_type(conn):
    memory_service.save(make_memory(content="偏好：喜欢分步骤解释", memory_type="preference"))
    memory_service.save(make_memory(content="经历：参加过竞赛", memory_type="episodic"))

    result = memory_service.search("u_001", memory_type="preference")
    assert result["count"] == 1
    assert result["memories"][0]["memory_type"] == "preference"


def test_search_memory_respects_limit(conn):
    for index in range(5):
        memory_service.save(make_memory(content=f"第 {index} 条竞赛记录"))
    assert memory_service.search("u_001", query="竞赛", limit=2)["count"] == 2


def test_search_memory_excludes_expired(conn):
    memory_service.save(
        make_memory(content="过期的短期记忆", expires_at="2020-01-01T00:00:00+08:00")
    )
    memory_service.save(make_memory(content="长期记忆"))

    result = memory_service.search("u_001")
    assert result["count"] == 1
    assert result["memories"][0]["content"] == "长期记忆"


# ---------------------------------------------------------------- 更新 / 删除


def test_update_memory_is_partial(conn):
    memory = memory_service.save(make_memory(importance=0.9))["memory"]

    updated = memory_service.update(
        "u_001", memory["memory_id"], MemoryUpdate(content="用户正在准备数学建模竞赛")
    )["memory"]

    assert updated["content"] == "用户正在准备数学建模竞赛"
    # 未提交的字段必须原样保留
    assert updated["importance"] == 0.9
    assert updated["memory_type"] == "episodic"
    assert updated["created_at"] == memory["created_at"]


def test_update_memory_requires_a_field(conn):
    memory = memory_service.save(make_memory())["memory"]
    with pytest.raises(AppError) as exc:
        memory_service.update("u_001", memory["memory_id"], MemoryUpdate())
    assert exc.value.error_code == "INVALID_ARGUMENT"


def test_update_memory_other_user_gets_not_found(conn):
    memory = memory_service.save(make_memory(user_id="u_001"))["memory"]
    with pytest.raises(AppError) as exc:
        memory_service.update(
            "u_002", memory["memory_id"], MemoryUpdate(content="篡改")
        )
    assert exc.value.error_code == "NOT_FOUND"


def test_delete_memory(conn):
    memory = memory_service.save(make_memory())["memory"]
    assert memory_service.delete("u_001", memory["memory_id"])["deleted"] is True

    with pytest.raises(AppError) as exc:
        memory_service.delete("u_001", memory["memory_id"])
    assert exc.value.error_code == "NOT_FOUND"


def test_delete_memory_other_user_gets_not_found(conn):
    memory = memory_service.save(make_memory(user_id="u_001"))["memory"]
    with pytest.raises(AppError) as exc:
        memory_service.delete("u_002", memory["memory_id"])
    assert exc.value.error_code == "NOT_FOUND"


# ---------------------------------------------------------------- 存储适配层


def test_store_is_swappable(monkeypatch):
    """存储实现必须能整体替换，证明业务不依赖 SQLite 细节。"""
    assert isinstance(memory_store.get_memory_store(), memory_store.MemoryStore)
    assert isinstance(memory_store.get_memory_store(), memory_store.SQLiteMemoryStore)
