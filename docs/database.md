# 数据库说明

第一阶段使用 SQLite 单文件数据库，不引入 ORM。所有 SQL 集中在
[services/task_service.py](../backend/services/task_service.py)，全部使用参数化查询。

## 1. 数据库文件与初始化

| 项目 | 值 |
|---|---|
| 文件路径 | `backend/data/lingban.db`（由 `DATABASE_PATH` 环境变量可覆盖） |
| 初始化脚本 | [backend/database/init_db.py](../backend/database/init_db.py) |
| 初始化命令 | `python -m database.init_db`（工作目录必须在 `backend/`） |
| 幂等性 | 全部使用 `CREATE TABLE IF NOT EXISTS` / `CREATE INDEX IF NOT EXISTS`，可重复执行不丢数据 |
| 目录创建 | `db.get_connection()` 会自动 `mkdir -p data/`，无需手动建目录 |

## 2. tasks 表结构

```sql
CREATE TABLE IF NOT EXISTS tasks (
    task_id           TEXT PRIMARY KEY NOT NULL,
    user_id           TEXT NOT NULL,
    title             TEXT NOT NULL CHECK (length(trim(title)) > 0),
    description       TEXT NOT NULL DEFAULT '',
    priority          TEXT NOT NULL DEFAULT 'P1' CHECK (priority IN ('P0','P1','P2')),
    deadline          TEXT,
    estimated_minutes INTEGER CHECK (
                          estimated_minutes IS NULL
                          OR (typeof(estimated_minutes) = 'integer' AND estimated_minutes > 0)
                      ),
    status            TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','completed')),
    created_at        TEXT NOT NULL,
    completed_at      TEXT
);
```

| 字段 | 类型 | 空值 | 说明 | 写入方 |
|---|---|---|---|---|
| `task_id` | TEXT | 否 | 主键，`task_` + 32 位 uuid4 hex | 后端自动生成 |
| `user_id` | TEXT | 否 | 业务数据归属标识 | 调用方传入 |
| `title` | TEXT | 否 | 任务标题，DB 层也挡空白 | 调用方 |
| `description` | TEXT | 否（默认 `''`） | 允许空字符串，但不允许 NULL | 调用方，缺省 `''` |
| `priority` | TEXT | 否（默认 `P1`） | 只允许 `P0`/`P1`/`P2` | 调用方 |
| `deadline` | TEXT | 是 | ISO 8601 带时区字符串 | 调用方 |
| `estimated_minutes` | INTEGER | 是 | 必须 > 0 | 调用方 |
| `status` | TEXT | 否（默认 `pending`） | 只允许 `pending`/`completed` | 后端控制 |
| `created_at` | TEXT | 否 | 创建时间，UTC ISO 8601 | 后端自动写入 |
| `completed_at` | TEXT | 是 | 完成时间，只在首次完成时写入 | 后端自动写入 |

### 字段类型与约束说明

- **时间统一用 TEXT 存 ISO 8601 字符串**，而不是 SQLite 的 `DATETIME`：字符串按字典序即按时间排序，
  跨库迁移也不失真。写入统一 `datetime.now(timezone.utc).isoformat(timespec="seconds")`。
- **约束做了两层**：DB 层 `CHECK` 兜底（防止绕过应用层直接写库），应用层 Pydantic 先挡（给出可读的中文报错）。
  Pydantic 层的约束比 DB 层更严：`deadline` 的"必须带时区"只能在校验器里做。
- `description` 用 `NOT NULL DEFAULT ''` 而不是可空，避免"空描述"出现 NULL 和 '' 两种表示。
- `estimated_minutes` 额外用 `typeof(...) = 'integer'` 防止写入 `'abc'` 这类脏数据。

## 3. 索引

| 索引 | 覆盖查询 | 用途 |
|---|---|---|
| `idx_tasks_user_id` | `WHERE user_id = ?` | 用户维度过滤 |
| `idx_tasks_user_status` | `WHERE user_id = ? AND status = ?` | 用户 + 状态联合过滤（`get_tasks` 最热路径） |

`task_id` 是主键，自带唯一索引，`complete_task` 的 `WHERE user_id = ? AND task_id = ?` 直接命中主键。

## 4. 用户数据隔离的实现

隔离**不是靠前端传对参数**，而是靠三条：

1. **`get_tasks`**：SQL 永远带 `WHERE user_id = ?`，参数由调用方传入，无分支可绕过。
   ```sql
   SELECT * FROM tasks WHERE user_id = ? [AND status = ?]
   ```
2. **`complete_task`**：做的是 `UPDATE ... WHERE user_id = ? AND task_id = ?`，
   不是 `WHERE task_id = ?`。所以拿别人的 `task_id` 也匹配不到任何行。
3. **不泄露存在性**：`rowcount == 0` 时统一返回"任务不存在，或者不属于该用户"，
   不区分"真的不存在"和"存在但不是你的"，避免被探测。

已通过测试 `test_user_isolation` 验证：`u_002` 查不到 `u_001` 的任务，也不能完成它。

> `user_id` 与 `MCP_API_KEY` 是两个层面：API Key 是**服务访问凭证**（你能否调用这个服务），
> `user_id` 是**业务数据归属**（这些任务属于谁）。两者不能混用。
> 正式多用户场景需要建立可信的身份映射，不能只依赖大模型自己填 `user_id` —— 这是已知的后续风险点。

## 5. 事务与连接管理

[backend/database/db.py](../backend/database/db.py) 用 `@contextmanager` 封装：

- 进入时确保 `data/` 目录存在，`sqlite3.connect(...)`，并设置 `row_factory = sqlite3.Row`（可按列名取值）
- 正常退出 `commit()`，抛异常 `rollback()` 后重新抛出，`finally` 里一定 `close()`

## 6. 持久化验证

```powershell
# 建任务 → 关闭服务 → 重启 → 再查询，数据仍在
python main.py
# 另一个窗口用 MCP 调 add_task，然后 Ctrl+C 关闭服务
python main.py
# 再调 get_tasks，仍能查到之前创建的任务
```

数据库文件落盘在 `backend/data/lingban.db`，重启服务不丢。`*.db` 已在 `.gitignore` 中，不会进仓库。
