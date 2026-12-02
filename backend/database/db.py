import sqlite3
from contextlib import contextmanager

from config.settings import settings


@contextmanager
def get_connection():

    # 如果 data 文件夹不存在，则自动创建
    settings.database_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    # 建立数据库连接
    conn = sqlite3.connect(settings.database_path)

    # 允许通过字段名称访问查询结果
    conn.row_factory = sqlite3.Row

    try:
        yield conn

        # 操作成功后提交事务
        conn.commit()

    except Exception:

        # 操作失败时回滚
        conn.rollback()
        raise

    finally:

        # 无论是否成功，都关闭连接
        conn.close()