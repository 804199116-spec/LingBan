"""记忆存储适配层（MemoryStoreClient 的等价物）。

业务层（memory_service）只依赖 MemoryStore 这个接口，不直接依赖 SQL 或任何厂商 SDK。
当前实现是 SQLite；将来若接入华为 Memory Store，只需在 get_memory_store() 里换一个实现，
业务逻辑和 MCP 工具都不用改。

设计取舍（阶段二第一版）：
- 只做**关键词检索**，不做语义/向量检索；能力边界在工具描述和文档里写清楚；
- 所有查询强制带 user_id，越权在 SQL 层就断了；
- 过期记忆（expires_at 已过）默认不返回。
"""

import uuid
from datetime import datetime, timezone

from database import db

#: 相关性评分只做关键词命中比例，够用且零依赖
DEFAULT_LIMIT = 5
MAX_LIMIT = 50


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


class MemoryStore:
    """记忆存储接口。"""

    def save(
        self,
        user_id: str,
        content: str,
        memory_type: str,
        importance: float,
        source: str,
        expires_at: str | None = None,
    ) -> dict:
        raise NotImplementedError

    def get(self, user_id: str, memory_id: str) -> dict | None:
        raise NotImplementedError

    def search(
        self,
        user_id: str,
        query: str | None = None,
        memory_type: str | None = None,
        limit: int = DEFAULT_LIMIT,
    ) -> list[dict]:
        raise NotImplementedError

    def update(self, user_id: str, memory_id: str, changes: dict) -> dict | None:
        raise NotImplementedError

    def delete(self, user_id: str, memory_id: str) -> bool:
        raise NotImplementedError

    def count(self, user_id: str) -> int:
        raise NotImplementedError


class SQLiteMemoryStore(MemoryStore):
    """基于 SQLite 的默认实现：持久化 + 关键词检索。"""

    _COLUMNS = (
        "memory_id, user_id, content, memory_type, importance, "
        "source, created_at, updated_at, expires_at"
    )

    def save(
        self,
        user_id: str,
        content: str,
        memory_type: str,
        importance: float,
        source: str,
        expires_at: str | None = None,
    ) -> dict:
        memory_id = _new_id("mem")
        now = _now_iso()

        with db.get_connection() as conn:
            conn.execute(
                """
                INSERT INTO memories (
                    memory_id, user_id, content, memory_type, importance,
                    source, created_at, updated_at, expires_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    memory_id,
                    user_id,
                    content,
                    memory_type,
                    float(importance),
                    source,
                    now,
                    now,
                    expires_at,
                ),
            )
            row = conn.execute(
                f"SELECT {self._COLUMNS} FROM memories WHERE user_id = ? AND memory_id = ?",
                (user_id, memory_id),
            ).fetchone()

        return dict(row)

    def get(self, user_id: str, memory_id: str) -> dict | None:
        with db.get_connection() as conn:
            row = conn.execute(
                f"SELECT {self._COLUMNS} FROM memories WHERE user_id = ? AND memory_id = ?",
                (user_id, memory_id),
            ).fetchone()
        return dict(row) if row else None

    def search(
        self,
        user_id: str,
        query: str | None = None,
        memory_type: str | None = None,
        limit: int = DEFAULT_LIMIT,
    ) -> list[dict]:
        limit = max(1, min(int(limit or DEFAULT_LIMIT), MAX_LIMIT))
        now = _now_iso()

        sql = (
            f"SELECT {self._COLUMNS} FROM memories "
            "WHERE user_id = ? AND (expires_at IS NULL OR expires_at > ?)"
        )
        params: list[object] = [user_id, now]

        if memory_type:
            sql += " AND memory_type = ?"
            params.append(memory_type)

        tokens = [t for t in (query or "").split() if t]
        if tokens:
            sql += " AND (" + " OR ".join(["content LIKE ?"] * len(tokens)) + ")"
            params.extend(f"%{t}%" for t in tokens)

        with db.get_connection() as conn:
            rows = [dict(row) for row in conn.execute(sql, params).fetchall()]

        # 相关性：命中的关键词比例（没有 query 时不给分）
        for row in rows:
            if tokens:
                lowered = row["content"].lower()
                matched = sum(1 for t in tokens if t.lower() in lowered)
                row["relevance"] = round(matched / len(tokens), 3)
            else:
                row["relevance"] = None

        # 排序：相关性 → 重要度 → 创建时间倒序。
        # Python 的排序是稳定的，先按时间倒序，再按前两个键倒序即可。
        rows.sort(key=lambda r: r["created_at"], reverse=True)
        rows.sort(
            key=lambda r: (
                r["relevance"] if r["relevance"] is not None else 0.0,
                r["importance"] or 0.0,
            ),
            reverse=True,
        )
        return rows[:limit]

    def update(self, user_id: str, memory_id: str, changes: dict) -> dict | None:
        allowed = {"content", "memory_type", "importance", "source", "expires_at"}
        fields = [key for key in changes if key in allowed]
        if not fields:
            return self.get(user_id, memory_id)

        assignments = ", ".join(f"{key} = ?" for key in fields)
        values: list[object] = [changes[key] for key in fields]
        values.extend([_now_iso(), user_id, memory_id])

        with db.get_connection() as conn:
            cursor = conn.execute(
                f"UPDATE memories SET {assignments}, updated_at = ? "
                "WHERE user_id = ? AND memory_id = ?",
                values,
            )
            if cursor.rowcount == 0:
                return None
            row = conn.execute(
                f"SELECT {self._COLUMNS} FROM memories WHERE user_id = ? AND memory_id = ?",
                (user_id, memory_id),
            ).fetchone()

        return dict(row) if row else None

    def delete(self, user_id: str, memory_id: str) -> bool:
        with db.get_connection() as conn:
            cursor = conn.execute(
                "DELETE FROM memories WHERE user_id = ? AND memory_id = ?",
                (user_id, memory_id),
            )
        return cursor.rowcount > 0

    def count(self, user_id: str) -> int:
        with db.get_connection() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM memories WHERE user_id = ?", (user_id,)
            ).fetchone()
        return int(row["n"])


_STORE: MemoryStore = SQLiteMemoryStore()


def get_memory_store() -> MemoryStore:
    """接入华为 Memory Store 时，只改这里。"""
    return _STORE
