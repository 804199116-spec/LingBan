"""情绪状态：保存 / 近期查询 / 过期 / 数量上限 / 清除 / 枚举校验。"""

import pytest

import services.emotion_service as emotion_service
from database.models import EmotionCreate
from services.response import AppError


def make_emotion(**overrides) -> EmotionCreate:
    data = {"user_id": "u_001", "emotion": "tired", "intensity": 0.6, "confidence": 0.8}
    data.update(overrides)
    return EmotionCreate(**data)


def test_save_emotion_state(conn):
    state = emotion_service.save(
        make_emotion(user_need="emotional_support")
    )["emotion"]

    assert state["emotion_id"].startswith("emo_")
    assert state["emotion"] == "tired"
    assert state["intensity"] == 0.6
    assert state["confidence"] == 0.8
    assert state["user_need"] == "emotional_support"


@pytest.mark.parametrize(
    "field,value",
    [
        ("emotion", "疲惫"),  # 中文，不是约定枚举
        ("emotion", "happy"),
        ("intensity", -0.5),
        ("intensity", 1.5),
        ("confidence", 2),
        ("expires_at", "2026-12-03T15:00:00"),  # 缺时区
    ],
)
def test_save_emotion_rejects_bad_input(field, value):
    with pytest.raises(ValueError):
        make_emotion(**{field: value})


def test_recent_returns_newest_first(conn):
    # 直接写库，固定 created_at，保证排序断言稳定
    conn.execute(
        "INSERT INTO emotion_states (emotion_id, user_id, emotion, created_at) "
        "VALUES ('emo_old', 'u_001', 'calm', '2026-12-01T10:00:00+00:00')"
    )
    conn.execute(
        "INSERT INTO emotion_states (emotion_id, user_id, emotion, created_at) "
        "VALUES ('emo_new', 'u_001', 'anxiety', '2026-12-02T10:00:00+00:00')"
    )
    conn.commit()

    result = emotion_service.recent("u_001")
    assert result["count"] == 2
    assert result["emotions"][0]["emotion_id"] == "emo_new"
    assert result["current"]["emotion"] == "anxiety"


def test_recent_respects_limit(conn):
    for index in range(5):
        emotion_service.save(make_emotion())
    assert emotion_service.recent("u_001", limit=2)["count"] == 2


def test_recent_excludes_expired(conn):
    conn.execute(
        "INSERT INTO emotion_states (emotion_id, user_id, emotion, created_at, expires_at) "
        "VALUES ('emo_expired', 'u_001', 'anger', '2026-12-01T10:00:00+00:00', "
        "'2020-01-01T00:00:00+00:00')"
    )
    conn.commit()

    assert emotion_service.recent("u_001")["count"] == 0
    assert emotion_service.recent("u_001")["current"] is None


def test_emotion_records_are_capped(conn):
    """短期状态不能无限累积：每人最多保留 RETENTION 条。"""
    for _ in range(emotion_service.RETENTION + 5):
        emotion_service.save(make_emotion())

    total = conn.execute(
        "SELECT COUNT(*) AS n FROM emotion_states WHERE user_id = 'u_001'"
    ).fetchone()["n"]
    assert total <= emotion_service.RETENTION


def test_clear_emotion_state(conn):
    emotion_service.save(make_emotion())
    emotion_service.save(make_emotion(emotion="joy"))

    assert emotion_service.clear("u_001")["cleared"] == 2
    assert emotion_service.recent("u_001")["count"] == 0

    with pytest.raises(AppError) as exc:
        emotion_service.clear("u_001")
    assert exc.value.error_code == "NOT_FOUND"


def test_emotion_is_isolated_between_users(conn):
    emotion_service.save(make_emotion(user_id="u_001", emotion="joy"))

    assert emotion_service.recent("u_002")["count"] == 0
    with pytest.raises(AppError):
        emotion_service.clear("u_002")
