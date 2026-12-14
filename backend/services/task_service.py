"""任务业务逻辑：所有 SQL 都在这里，全部使用参数化查询。

返回**纯数据**（任务行 / 任务列表），统一的外层结构由 tools 层负责包。
"""

import uuid
from datetime import datetime, timezone

from database import db
from database.models import StatusFilter, TaskCreate, TaskUpdate
from services import response

# P0 排最前，然后按截止时间，最后按创建时间倒序
_ORDER_BY = """
ORDER BY CASE priority
             WHEN 'P0' THEN 0
             WHEN 'P1' THEN 1
             ELSE 2
         END,
         COALESCE(deadline, '9999-12-31') ASC,
         created_at DESC
"""

_COLUMNS = (
    "task_id, user_id, title, description, priority, deadline, "
    "estimated_minutes, status, created_at, completed_at"
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def add_task(payload: TaskCreate) -> dict:
    task_id = f"task_{uuid.uuid4().hex}"
    created_at = _utc_now()

    with db.get_connection() as conn:
        conn.execute(
            """
            INSERT INTO tasks (
                task_id, user_id, title, description, priority,
                deadline, estimated_minutes, status, created_at, completed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, NULL)
            """,
            (
                task_id,
                payload.user_id,
                payload.title,
                payload.description,
                payload.priority,
                payload.deadline,
                payload.estimated_minutes,
                created_at,
            ),
        )
        row = conn.execute(
            f"SELECT {_COLUMNS} FROM tasks WHERE task_id = ?", (task_id,)
        ).fetchone()

    return dict(row)


def get_tasks(user_id: str, status: StatusFilter = "all") -> dict:
    sql = f"SELECT {_COLUMNS} FROM tasks WHERE user_id = ?"
    params: list[object] = [user_id]

    if status != "all":
        sql += " AND status = ?"
        params.append(status)

    sql += " " + _ORDER_BY

    with db.get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()

    return {"status": status, "count": len(rows), "tasks": [dict(row) for row in rows]}


def complete_task(user_id: str, task_id: str) -> dict:
    """幂等完成：重复调用都成功，但 completed_at 保留第一次的时间。"""
    completed_at = _utc_now()

    with db.get_connection() as conn:
        cursor = conn.execute(
            """
            UPDATE tasks
               SET status = 'completed',
                   completed_at = COALESCE(completed_at, ?)
             WHERE user_id = ? AND task_id = ?
            """,
            (completed_at, user_id, task_id),
        )

        # rowcount == 0 只可能是：任务不存在，或者不属于这个用户
        if cursor.rowcount == 0:
            raise response.not_found("任务不存在，或者不属于该用户")

        row = conn.execute(
            f"SELECT {_COLUMNS} FROM tasks WHERE user_id = ? AND task_id = ?",
            (user_id, task_id),
        ).fetchone()

    return dict(row)


def update_task(user_id: str, task_id: str, payload: TaskUpdate) -> dict:
    """只更新当前用户指定任务的显式字段。"""
    changes = payload.changes()
    if not changes:
        raise ValueError("至少提供一个需要更新的任务字段")
    allowed = {"title", "description", "priority", "deadline", "estimated_minutes"}
    if set(changes) - allowed:
        raise ValueError("包含不支持的任务字段")
    assignments = ", ".join(f"{field} = ?" for field in changes)
    values = list(changes.values())
    with db.get_connection() as conn:
        cursor = conn.execute(
            f"UPDATE tasks SET {assignments} WHERE user_id = ? AND task_id = ?",
            (*values, user_id, task_id),
        )
        if cursor.rowcount == 0:
            raise response.not_found("任务不存在，或者不属于该用户")
        row = conn.execute(
            f"SELECT {_COLUMNS} FROM tasks WHERE user_id = ? AND task_id = ?",
            (user_id, task_id),
        ).fetchone()
    return dict(row)


def delete_task(user_id: str, task_id: str) -> dict:
    """永久删除当前用户指定任务；不暴露其他用户的记录是否存在。"""
    with db.get_connection() as conn:
        cursor = conn.execute(
            "DELETE FROM tasks WHERE user_id = ? AND task_id = ?",
            (user_id, task_id),
        )
        if cursor.rowcount == 0:
            raise response.not_found("任务不存在，或者不属于该用户")
    return {"task_id": task_id, "deleted": True}


def restore_task(user_id: str, task_id: str) -> dict:
    """将已完成任务恢复为待完成；重复恢复保持幂等。"""
    with db.get_connection() as conn:
        cursor = conn.execute(
            """
            UPDATE tasks
               SET status = 'pending',
                   completed_at = NULL
             WHERE user_id = ? AND task_id = ?
            """,
            (user_id, task_id),
        )
        if cursor.rowcount == 0:
            raise response.not_found("任务不存在，或者不属于该用户")
        row = conn.execute(
            f"SELECT {_COLUMNS} FROM tasks WHERE user_id = ? AND task_id = ?",
            (user_id, task_id),
        ).fetchone()
    return dict(row)
