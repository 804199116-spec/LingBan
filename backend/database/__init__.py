"""database 包：只暴露数据库连接，建表逻辑在 init_db 模块里。"""

from database.db import get_connection

__all__ = ["get_connection"]
