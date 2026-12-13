"""测试公共夹具。

所有测试都跑在**内存 SQLite** 上：真跑 SQL、真走 Pydantic 校验和 MCP 协议，
但不会碰到 data/lingban.db，也不会污染真实数据。
"""

import sqlite3
from contextlib import contextmanager

import pytest

import database.db as db_module
from database.init_db import create_schema


@pytest.fixture()
def conn(monkeypatch):
    """建一个内存库并替换掉全局连接函数，让所有 services 都走它。"""
    connection = sqlite3.connect(":memory:", check_same_thread=False)
    connection.row_factory = sqlite3.Row
    create_schema(connection)
    connection.commit()

    @contextmanager
    def fake_get_connection():
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise

    monkeypatch.setattr(db_module, "get_connection", fake_get_connection)
    yield connection
    connection.close()
