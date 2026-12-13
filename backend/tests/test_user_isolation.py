"""多用户隔离专项：四个业务域交叉验证。

验收标准：任何用户都不能读到或改到另一个用户的数据。
"""

import pytest

import services.emotion_service as emotion_service
import services.memory_service as memory_service
import services.profile_service as profile_service
import services.task_service as task_service
from database.models import EmotionCreate, MemoryCreate, ProfileUpdate, TaskCreate
from services.response import AppError


def test_task_isolation(conn):
    task = task_service.add_task(TaskCreate(user_id="alice", title="alice 的任务"))

    assert task_service.get_tasks("bob")["count"] == 0
    with pytest.raises(AppError) as exc:
        task_service.complete_task("bob", task["task_id"])
    assert exc.value.error_code == "NOT_FOUND"


def test_memory_isolation(conn):
    memory = memory_service.save(
        MemoryCreate(user_id="alice", content="alice 在准备竞赛")
    )["memory"]

    # 读不到
    assert memory_service.search("bob")["count"] == 0
    # 改不了
    with pytest.raises(AppError) as exc:
        memory_service.update("bob", memory["memory_id"], _memory_update())
    assert exc.value.error_code == "NOT_FOUND"
    # 删不了
    with pytest.raises(AppError) as exc:
        memory_service.delete("bob", memory["memory_id"])
    assert exc.value.error_code == "NOT_FOUND"
    # alice 自己的记忆没被影响
    assert memory_service.search("alice")["count"] == 1


def test_profile_isolation(conn):
    profile_service.update("alice", ProfileUpdate(interests=["编程"], goals="拿奖学金"))

    bob = profile_service.get("bob")
    assert bob["exists"] is False
    assert bob["profile"]["interests"] == []

    # bob 更新自己的画像，不会覆盖 alice 的
    profile_service.update("bob", ProfileUpdate(goals="找实习"))
    assert profile_service.get("alice")["profile"]["goals"] == "拿奖学金"
    assert profile_service.get("bob")["profile"]["goals"] == "找实习"

    # bob 也不能删 alice 的画像（delete 只按自己的 user_id 删）
    profile_service.delete("bob")
    assert profile_service.get("alice")["exists"] is True


def test_emotion_isolation(conn):
    emotion_service.save(EmotionCreate(user_id="alice", emotion="sadness"))

    assert emotion_service.recent("bob")["count"] == 0
    with pytest.raises(AppError):
        emotion_service.clear("bob")
    assert emotion_service.recent("alice")["count"] == 1


def test_same_user_id_shared_across_domains(conn):
    """同一个 user_id 的任务/记忆/画像/情绪互不干扰，但都归属同一个人。"""
    task_service.add_task(TaskCreate(user_id="alice", title="写周报"))
    memory_service.save(MemoryCreate(user_id="alice", content="alice 喜欢简洁的回答"))
    profile_service.update("alice", ProfileUpdate(interests=["写作"]))
    emotion_service.save(EmotionCreate(user_id="alice", emotion="calm"))

    assert task_service.get_tasks("alice")["count"] == 1
    assert memory_service.search("alice")["count"] == 1
    assert profile_service.get("alice")["exists"] is True
    assert emotion_service.recent("alice")["count"] == 1


def _memory_update():
    from database.models import MemoryUpdate

    return MemoryUpdate(content="篡改内容")
