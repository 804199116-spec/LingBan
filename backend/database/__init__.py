from database.db import get_connection


def init_db():

    with get_connection() as conn:

        conn.execute("""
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
                    CHECK (
                        status IN ('pending', 'completed')
                    ),

                created_at TEXT NOT NULL,
                completed_at TEXT
            )
        """)

        # 用户 ID 索引
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_tasks_user_id
            ON tasks(user_id)
        """)

        # 用户 ID 和任务状态的联合索引
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_tasks_user_status
            ON tasks(user_id, status)
        """)

    print("Database initialized successfully.")


if __name__ == "__main__":
    init_db()