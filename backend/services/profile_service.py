"""用户画像业务逻辑。

画像与记忆的区别：记忆记录具体事实/经历，画像是从多条信息归纳出的当前状态。
因此这里做的是**局部更新**：只覆盖调用方显式传进来的字段，绝不整条重写。
"""

import json
import uuid
from datetime import datetime, timezone

from database import db
from database.models import ProfileUpdate
from services import response

_COLUMNS = (
    "profile_id, user_id, user_segment, role, knowledge_level, "
    "learning_work, interests, interaction_preferences, goals, "
    "last_source, created_at, updated_at"
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _empty(user_id: str) -> dict:
    """没有画像时的默认结构；不报错，让调用方自己判断 exists。"""
    return {
        "profile_id": None,
        "user_id": user_id,
        "user_segment": None,
        "role": None,
        "knowledge_level": None,
        "learning_work": None,
        "interests": [],
        "interaction_preferences": None,
        "goals": None,
        "last_source": None,
        "created_at": None,
        "updated_at": None,
    }


def _to_profile(row) -> dict:
    data = dict(row)
    raw = data.get("interests")
    if raw:
        try:
            data["interests"] = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            data["interests"] = []
    else:
        data["interests"] = []
    return data


def get(user_id: str) -> dict:
    with db.get_connection() as conn:
        row = conn.execute(
            f"SELECT {_COLUMNS} FROM user_profiles WHERE user_id = ?", (user_id,)
        ).fetchone()

    if row is None:
        return {"exists": False, "profile": _empty(user_id)}

    return {"exists": True, "profile": _to_profile(row)}


def update(user_id: str, payload: ProfileUpdate, source: str = "conversation") -> dict:
    changes = payload.changes()
    if not changes:
        raise response.invalid_argument(
            "至少要提供一个要更新的字段：learning_work / interests / "
            "interaction_preferences / goals"
        )

    assignments: list[str] = []
    values: list[object] = []
    for key, value in changes.items():
        assignments.append(f"{key} = ?")
        # interests 存成 JSON 文本，schema 固定为字符串数组
        values.append(json.dumps(value, ensure_ascii=False) if key == "interests" else value)

    now = _now_iso()

    with db.get_connection() as conn:
        row = conn.execute(
            "SELECT profile_id FROM user_profiles WHERE user_id = ?", (user_id,)
        ).fetchone()

        if row is None:
            conn.execute(
                """
                INSERT INTO user_profiles (
                    profile_id, user_id, user_segment, role, knowledge_level,
                    learning_work, interests, interaction_preferences, goals,
                    last_source, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"profile_{uuid.uuid4().hex}",
                    user_id,
                    changes.get("user_segment"),
                    changes.get("role"),
                    changes.get("knowledge_level"),
                    changes.get("learning_work"),
                    json.dumps(changes["interests"], ensure_ascii=False)
                    if "interests" in changes
                    else None,
                    changes.get("interaction_preferences"),
                    changes.get("goals"),
                    source,
                    now,
                    now,
                ),
            )
        else:
            # 局部更新：只 SET 传进来的字段，其余保持原值
            conn.execute(
                f"UPDATE user_profiles SET {', '.join(assignments)}, "
                "last_source = ?, updated_at = ? WHERE user_id = ?",
                (*values, source, now, user_id),
            )

        updated = conn.execute(
            f"SELECT {_COLUMNS} FROM user_profiles WHERE user_id = ?", (user_id,)
        ).fetchone()

    return {"exists": True, "profile": _to_profile(updated)}


def delete(user_id: str) -> dict:
    """用户明确要求清除画像时使用。"""
    with db.get_connection() as conn:
        cursor = conn.execute("DELETE FROM user_profiles WHERE user_id = ?", (user_id,))
    if cursor.rowcount == 0:
        raise response.not_found("该用户还没有画像")
    return {"user_id": user_id, "deleted": True}
