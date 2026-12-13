"""情绪状态业务逻辑。

定位：情绪是**短期状态**，不是人格标签，也不是医学诊断。
- 每次保存都做一次清理：过期记录删掉，每人最多保留 RETENTION 条；
- 只有用户明确要求时才会清空；
- 不根据单次情绪推断长期性格。
"""

import uuid
from datetime import datetime, timezone

from database import db
from database.models import EmotionCreate
from services import response

_COLUMNS = (
    "emotion_id, user_id, emotion, intensity, confidence, "
    "user_need, created_at, expires_at"
)

#: 每个用户最多保留的情绪记录条数，避免无限累积
RETENTION = 20


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _prune(conn, user_id: str) -> None:
    now = _now_iso()
    # 1) 删掉已过期的
    conn.execute(
        "DELETE FROM emotion_states WHERE user_id = ? AND expires_at IS NOT NULL AND expires_at <= ?",
        (user_id, now),
    )
    # 2) 只保留最近 RETENTION 条。
    #    created_at 只精确到秒，同一秒插入的多条会打平，所以用 rowid 兜底，
    #    保证"刚写入的那条"一定在保留集合里，不会被自己挤掉。
    conn.execute(
        """
        DELETE FROM emotion_states
         WHERE user_id = ?
           AND emotion_id NOT IN (
               SELECT emotion_id FROM emotion_states
                WHERE user_id = ?
                ORDER BY created_at DESC, rowid DESC
                LIMIT ?
           )
        """,
        (user_id, user_id, RETENTION),
    )


def save(payload: EmotionCreate) -> dict:
    emotion_id = f"emo_{uuid.uuid4().hex}"
    created_at = _now_iso()

    with db.get_connection() as conn:
        conn.execute(
            """
            INSERT INTO emotion_states (
                emotion_id, user_id, emotion, intensity,
                confidence, user_need, created_at, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                emotion_id,
                payload.user_id,
                payload.emotion,
                payload.intensity,
                payload.confidence,
                payload.user_need,
                created_at,
                payload.expires_at,
            ),
        )
        row = conn.execute(
            f"SELECT {_COLUMNS} FROM emotion_states WHERE user_id = ? AND emotion_id = ?",
            (payload.user_id, emotion_id),
        ).fetchone()
        _prune(conn, payload.user_id)

    return {"emotion": dict(row)}


def recent(user_id: str, limit: int = 5) -> dict:
    limit = max(1, min(int(limit or 5), RETENTION))
    now = _now_iso()

    with db.get_connection() as conn:
        rows = conn.execute(
            f"""
            SELECT {_COLUMNS} FROM emotion_states
             WHERE user_id = ? AND (expires_at IS NULL OR expires_at > ?)
             ORDER BY created_at DESC, rowid DESC
             LIMIT ?
            """,
            (user_id, now, limit),
        ).fetchall()

    states = [dict(row) for row in rows]
    return {
        "count": len(states),
        "emotions": states,
        # 当前状态取最近一条，供 AgentArts 直接使用
        "current": states[0] if states else None,
    }


def clear(user_id: str) -> dict:
    with db.get_connection() as conn:
        cursor = conn.execute("DELETE FROM emotion_states WHERE user_id = ?", (user_id,))
    if cursor.rowcount == 0:
        raise response.not_found("该用户没有可清除的情绪记录")
    return {"user_id": user_id, "cleared": cursor.rowcount}
