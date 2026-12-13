"""用户画像：无画像默认结构 / 局部更新 / 用户隔离 / 删除。"""

import json

import pytest

import services.profile_service as profile_service
from database.models import ProfileUpdate
from services.response import AppError


def test_get_profile_when_missing_returns_default(conn):
    result = profile_service.get("u_001")

    assert result["exists"] is False
    profile = result["profile"]
    assert profile["user_id"] == "u_001"
    assert profile["interests"] == []
    assert profile["goals"] is None
    assert profile["updated_at"] is None


def test_update_profile_creates_row(conn):
    result = profile_service.update(
        "u_001",
        ProfileUpdate(
            learning_work="计算机专业，正在准备竞赛",
            interests=["编程", "桌宠"],
            interaction_preferences="喜欢分步骤解释",
            goals="这学期拿奖学金",
        ),
    )

    assert result["exists"] is True
    profile = result["profile"]
    assert profile["interests"] == ["编程", "桌宠"]
    assert profile["goals"] == "这学期拿奖学金"
    assert profile["last_source"] == "conversation"
    assert profile["updated_at"]

    # interests 在库里是 JSON 文本，schema 固定为字符串数组
    row = conn.execute("SELECT interests FROM user_profiles WHERE user_id = ?", ("u_001",)).fetchone()
    assert json.loads(row["interests"]) == ["编程", "桌宠"]


def test_update_profile_is_partial(conn):
    profile_service.update(
        "u_001",
        ProfileUpdate(learning_work="计算机专业", interests=["编程"], goals="拿奖学金"),
    )

    # 只更新 goals，其他字段必须原样保留
    result = profile_service.update("u_001", ProfileUpdate(goals="找一份实习"))
    profile = result["profile"]

    assert profile["goals"] == "找一份实习"
    assert profile["learning_work"] == "计算机专业"
    assert profile["interests"] == ["编程"]


def test_update_profile_requires_a_field(conn):
    with pytest.raises(AppError) as exc:
        profile_service.update("u_001", ProfileUpdate())
    assert exc.value.error_code == "INVALID_ARGUMENT"


def test_profile_is_isolated_between_users(conn):
    profile_service.update("u_001", ProfileUpdate(interests=["编程"]))
    profile_service.update("u_002", ProfileUpdate(interests=["摄影"]))

    assert profile_service.get("u_001")["profile"]["interests"] == ["编程"]
    assert profile_service.get("u_002")["profile"]["interests"] == ["摄影"]
    assert profile_service.get("u_003")["exists"] is False


def test_interests_are_deduplicated(conn):
    result = profile_service.update(
        "u_001", ProfileUpdate(interests=["编程", "编程", " 桌宠 "])
    )
    assert result["profile"]["interests"] == ["编程", "桌宠"]


def test_delete_profile(conn):
    profile_service.update("u_001", ProfileUpdate(goals="拿奖学金"))

    assert profile_service.delete("u_001")["deleted"] is True
    assert profile_service.get("u_001")["exists"] is False

    with pytest.raises(AppError) as exc:
        profile_service.delete("u_001")
    assert exc.value.error_code == "NOT_FOUND"
