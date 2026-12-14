"""数据库初始化：建表 + 建索引（幂等，可重复执行，也就是本项目的"迁移脚本"）。

第二阶段新增三张表：memories、user_profiles、emotion_states。
全部使用 CREATE TABLE IF NOT EXISTS，所以你已有的 tasks 数据不会被影响。

运行方式（必须在 backend 目录下）：
    .\\.venv\\Scripts\\python.exe -m database.init_db

数据备份（不用装任何工具）：
    .\\.venv\\Scripts\\python.exe -c "import sqlite3;s=sqlite3.connect('data/lingban.db');d=sqlite3.connect('data/lingban.backup.db');s.backup(d);d.close();print('backup done')"
"""

import sqlite3

from database import db

SCHEMA_TASKS = """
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

SCHEMA_MEMORIES = """
CREATE TABLE IF NOT EXISTS memories (
    memory_id TEXT PRIMARY KEY NOT NULL,
    user_id TEXT NOT NULL,
    content TEXT NOT NULL
        CHECK (length(trim(content)) > 0),
    memory_type TEXT NOT NULL DEFAULT 'episodic'
        CHECK (memory_type IN ('summary', 'semantic', 'preference', 'episodic')),
    importance REAL NOT NULL DEFAULT 0.5
        CHECK (importance >= 0 AND importance <= 1),
    source TEXT NOT NULL DEFAULT 'conversation',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    expires_at TEXT
)
"""

SCHEMA_USER_PROFILES = """
CREATE TABLE IF NOT EXISTS user_profiles (
    profile_id TEXT PRIMARY KEY NOT NULL,
    user_id TEXT NOT NULL UNIQUE,
    learning_work TEXT,
    interests TEXT,
    interaction_preferences TEXT,
    goals TEXT,
    user_segment TEXT,
    role TEXT,
    knowledge_level TEXT,
    last_source TEXT NOT NULL DEFAULT 'conversation',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""

SCHEMA_EMOTION_STATES = """
CREATE TABLE IF NOT EXISTS emotion_states (
    emotion_id TEXT PRIMARY KEY NOT NULL,
    user_id TEXT NOT NULL,
    emotion TEXT NOT NULL
        CHECK (emotion IN ('joy', 'sadness', 'anxiety', 'anger',
                           'tired', 'calm', 'uncertain')),
    intensity REAL
        CHECK (intensity IS NULL OR (intensity >= 0 AND intensity <= 1)),
    confidence REAL
        CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1)),
    user_need TEXT,
    created_at TEXT NOT NULL,
    expires_at TEXT
)
"""

TABLES = (SCHEMA_TASKS, SCHEMA_MEMORIES, SCHEMA_USER_PROFILES, SCHEMA_EMOTION_STATES)

INDEXES = (
    # 任务
    "CREATE INDEX IF NOT EXISTS idx_tasks_user_id ON tasks(user_id)",
    "CREATE INDEX IF NOT EXISTS idx_tasks_user_status ON tasks(user_id, status)",
    # 记忆：按用户、按用户+类型、按用户+创建时间
    "CREATE INDEX IF NOT EXISTS idx_memories_user_id ON memories(user_id)",
    "CREATE INDEX IF NOT EXISTS idx_memories_user_type ON memories(user_id, memory_type)",
    "CREATE INDEX IF NOT EXISTS idx_memories_user_created ON memories(user_id, created_at)",
    # 画像：user_id 上是 UNIQUE 约束，本身已有索引，这里补一个显式的便于读
    "CREATE INDEX IF NOT EXISTS idx_profiles_user_id ON user_profiles(user_id)",
    # 情绪：按用户 + 时间倒序取最近记录
    "CREATE INDEX IF NOT EXISTS idx_emotion_user_created ON emotion_states(user_id, created_at)",
)


def migrate_user_profiles(connection) -> None:
    """为已有 user_profiles 表补充画像字段；只增列，不覆盖或删除旧数据。"""
    existing = {
        row["name"] if isinstance(row, sqlite3.Row) else row[1]
        for row in connection.execute("PRAGMA table_info(user_profiles)")
    }
    for column in ("user_segment", "role", "knowledge_level"):
        if column not in existing:
            connection.execute(f"ALTER TABLE user_profiles ADD COLUMN {column} TEXT")


def create_schema(connection) -> None:
    """在给定连接上建表、执行幂等迁移并建索引。"""
    for statement in TABLES:
        connection.execute(statement)
    migrate_user_profiles(connection)
    for statement in INDEXES:
        connection.execute(statement)


def init_db() -> None:
    """建表 + 建索引。已存在则跳过，不会丢数据。"""
    with db.get_connection() as conn:
        create_schema(conn)


if __name__ == "__main__":
    init_db()
    print("Database initialized successfully.")
