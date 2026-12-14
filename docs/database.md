# 数据库说明（第二阶段）

SQLite 单文件数据库，不引入 ORM。所有 SQL 集中在 `backend/services/*_service.py`
和 `backend/services/memory_store.py`，全部使用参数化查询。

## 1. 文件与初始化（含迁移）

| 项目 | 值 |
|---|---|
| 文件路径 | `backend/data/lingban.db`（可用环境变量 `DATABASE_PATH` 覆盖） |
| 初始化/迁移脚本 | [backend/database/init_db.py](../backend/database/init_db.py) |
| 命令 | `python -m database.init_db`（工作目录必须是 `backend/`） |
| 迁移方式 | 全部 `CREATE TABLE IF NOT EXISTS` / `CREATE INDEX IF NOT EXISTS`，**幂等**，可反复执行 |
| 目录创建 | `db.get_connection()` 自动 `mkdir -p data/` |

> 初始化脚本会幂等创建表，并为已有的 `user_profiles` 表补充 `user_segment`、`role`、`knowledge_level` 三列。
> 迁移只增加字段，不覆盖已有画像、任务、记忆或情绪数据。

### 数据备份（零依赖）

```powershell
cd backend
.\.venv\Scripts\python.exe -c "import sqlite3;s=sqlite3.connect('data/lingban.db');d=sqlite3.connect('data/lingban.backup.db');s.backup(d);d.close();print('backup done')"
```

恢复：把 `lingban.backup.db` 改名成 `lingban.db`（先停服务）。

## 2. 四张表

### tasks（阶段一，未改动）

| 字段 | 类型 | 空值 | 说明 |
|---|---|---|---|
| `task_id` | TEXT | 否 | 主键，`task_` + uuid |
| `user_id` | TEXT | 否 | 归属用户 |
| `title` | TEXT | 否 | DB 层也挡空白 |
| `description` | TEXT | 否（默认 `''`） | 允许空串，不允许 NULL |
| `priority` | TEXT | 否（默认 `P1`） | `P0/P1/P2` |
| `deadline` | TEXT | 是 | ISO 8601 带时区 |
| `estimated_minutes` | INTEGER | 是 | > 0 |
| `status` | TEXT | 否（默认 `pending`） | `pending/completed` |
| `created_at` | TEXT | 否 | UTC ISO 8601 |
| `completed_at` | TEXT | 是 | 首次完成时间 |

### memories（长期记忆）

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| `memory_id` | TEXT | 主键 | `mem_` + uuid |
| `user_id` | TEXT | NOT NULL | 归属用户 |
| `content` | TEXT | 非空、去空白后长度 > 0、应用层限 2000 字 | 单条明确内容 |
| `memory_type` | TEXT | `summary/semantic/preference/episodic` | 记忆类型 |
| `importance` | REAL | 0 ≤ x ≤ 1 | 重要度 |
| `source` | TEXT | 默认 `conversation` | 来源 |
| `created_at` / `updated_at` | TEXT | NOT NULL | 创建/最后更新时间 |
| `expires_at` | TEXT | 可空 | 过了就不参与检索 |

### user_profiles（用户画像）

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| `profile_id` | TEXT | 主键 | `profile_` + uuid |
| `user_id` | TEXT | **UNIQUE** | 一个用户一份画像 |
| `user_segment` | TEXT | 可空 | 用户群体，例如学生、教师、职场人士；仅记录明确自述 |
| `role` | TEXT | 可空 | 具体身份或岗位 |
| `knowledge_level` | TEXT | 可空 | 相关领域知识水平，例如 C++ 初学者 |
| `learning_work` | TEXT | 可空 | 学习方向/项目目标 |
| `interests` | TEXT | 可空 | **JSON 字符串数组**，最多 20 项 |
| `interaction_preferences` | TEXT | 可空 | 例如"喜欢分步骤解释" |
| `goals` | TEXT | 可空 | 当前目标 |
| `last_source` | TEXT | 默认 `conversation` | 最近一次更新来源（便于校正） |
| `created_at` / `updated_at` | TEXT | NOT NULL | 更新时间每次成功更新都刷新 |

### emotion_states（情绪状态）

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| `emotion_id` | TEXT | 主键 | `emo_` + uuid |
| `user_id` | TEXT | NOT NULL | 归属用户 |
| `emotion` | TEXT | `joy/sadness/anxiety/anger/tired/calm/uncertain` | 与 AgentArts 约定的枚举 |
| `intensity` | REAL | 可空，0 ≤ x ≤ 1 | 强度 |
| `confidence` | REAL | 可空，0 ≤ x ≤ 1 | 模型置信度 |
| `user_need` | TEXT | 可空 | `emotional_support/problemsolving/listening/celebration` |
| `created_at` | TEXT | NOT NULL | 记录时间 |
| `expires_at` | TEXT | 可空 | 短期状态可设过期 |

## 3. 索引

| 索引 | 表 | 覆盖查询 |
|---|---|---|
| `idx_tasks_user_id` | tasks | 按用户过滤 |
| `idx_tasks_user_status` | tasks | 用户 + 状态 |
| `idx_memories_user_id` | memories | 按用户检索 |
| `idx_memories_user_type` | memories | 用户 + 记忆类型 |
| `idx_memories_user_created` | memories | 用户 + 时间排序 |
| `idx_profiles_user_id` | user_profiles | 按用户读取（`UNIQUE` 已有隐式索引，这是显式备份） |
| `idx_emotion_user_created` | emotion_states | 用户 + 最近记录 |

## 4. 数据隔离怎么实现的

**四条业务线共用同一套原则：SQL 永远同时带 `user_id` 和主键**。

| 操作 | 关键 SQL 片段 |
|---|---|
| 读记忆 | `WHERE user_id = ?`（+ `memory_type`、`expires_at`） |
| 改/删记忆 | `WHERE user_id = ? AND memory_id = ?` |
| 读画像 | `WHERE user_id = ?`（`user_id` 上有 UNIQUE） |
| 清情绪 | `DELETE ... WHERE user_id = ?` |
| 完成任务 | `WHERE user_id = ? AND task_id = ?` |

`rowcount == 0` 时统一返回 `NOT_FOUND`，**不区分**"不存在"和"不是你的"，
避免被用来探测别人的数据是否存在。已由 `tests/test_user_isolation.py` 覆盖。

> `user_id` 与 `MCP_API_KEY` 是两层：API Key 是**服务访问凭证**，`user_id` 是**数据归属**。
> 正式多用户场景仍需建立可信身份映射，不能只依赖模型自填 `user_id`。

## 5. 事务与连接

`backend/database/db.py` 用 `@contextmanager` 封装：进入时确保目录存在、开连接、
设置 `row_factory = sqlite3.Row`；正常结束 `commit()`，异常 `rollback()` 并重抛，
`finally` 一定 `close()`。

## 6. 有效期与容量控制

| 对象 | 规则 |
|---|---|
| 记忆 | `expires_at` 过期后不参与检索（数据保留，可后续做归档） |
| 情绪 | 每次保存时清理过期记录，且每人最多保留 **20** 条（`emotion_service.RETENTION`） |
| 任务 | 不自动清理 |

## 7. 与其他存储的分工

| 存储 | 存什么 | 状态 |
|---|---|---|
| SQLite | 任务、记忆、画像、情绪的**结构化数据** | 当前唯一数据源 |
| 华为 Memory Store | 语义检索用的记忆文本（若接入） | **未接入**；已通过 `services/memory_store.py` 的 `MemoryStore` 接口预留替换点 |

接入 Memory Store 时只需替换 `get_memory_store()` 的实现，业务层与 MCP 工具不变。
