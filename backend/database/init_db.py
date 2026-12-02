"""数据库初始化：创建 tasks 表与索引（幂等，可重复执行）。

运行方式（必须在 backend 目录下，用 -m 才能正确解析包导入）：
    .\\.venv\\Scripts\\python.exe -m database.init_db
"""

from database.db import get_connection

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY NOT NULL,
    user_id TEXT NOT NULL,
    title TEXT NOT NULL
        CHECK (length(trim(title)) > 0),
    description TEXT NOT NULL DEFAULT '',
    priority TEXT NOT NULL DEFAULT 'P1'
        CHECK (priority IN ('P0', 'P1', 'P2')),
    deadline TEXT,
    estimated_minutes INTEGER
        CHECK (
            estimated_minutes IS NULL
            OR (
                typeof(estimated_minutes) = 'integer'
                AND estimated_minutes > 0
            )
        ),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'completed')),
    created_at TEXT NOT NULL,
    completed_at TEXT
)
"""

INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_tasks_user_id ON tasks(user_id)",
    "CREATE INDEX IF NOT EXISTS idx_tasks_user_status ON tasks(user_id, status)",
)


def init_db() -> None:
    """建表 + 建索引。已存在则跳过，不会丢数据。"""
    with get_connection() as conn:
        conn.execute(SCHEMA)
        for statement in INDEXES:
            conn.execute(statement)


if __name__ == "__main__":
    init_db()
    print("Database initialized successfully.")
