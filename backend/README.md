# LingBan 后端（第二版）

基于 MCP 协议的任务 + 长期记忆 + 用户画像 + 情绪状态服务。
AgentArts 通过 `tools/list` 发现 16 个工具，通过 `tools/call` 调用，真实读写 SQLite。
**不是普通 REST API。**

## 环境要求

- Python 3.11 及以上（当前虚拟环境 3.14.7）
- 无外部数据库、无额外第三方依赖（阶段二只用了标准库 + 已有依赖）

## 安装

```powershell
cd backend
.\.venv\Scripts\activate
pip install -r requirements.txt
```

## 配置

复制 `.env.example` 为 `.env`：

| 变量 | 说明 | 默认值 |
|---|---|---|
| `MCP_HOST` | 监听地址。本机调试 `127.0.0.1`；要公网访问必须 `0.0.0.0` | `127.0.0.1` |
| `MCP_PORT` | 端口 | `8000` |
| `MCP_API_KEY` | 服务访问密钥。**为空时所有 `/mcp` 请求一律 401** | 空 |
| `DATABASE_PATH` | 可选，数据库文件路径 | `backend/data/lingban.db` |

`.env` 已被 gitignore，**不要提交**。

## 启动

```powershell
# 1) 建库 / 迁移（幂等，可反复执行；旧画像表会补充三列，不覆盖已有数据）
.\.venv\Scripts\python.exe -m database.init_db
# 成功输出：Database initialized successfully.

# 2) 启动服务（main.py 也会自动建表）
.\.venv\Scripts\python.exe main.py
# 或
.\.venv\Scripts\python.exe -m uvicorn main:app --host 0.0.0.0 --port 8000
```

> ⚠️ 建库必须用 `-m` 方式。直接 `python database\init_db.py` 会 `ModuleNotFoundError`。

## MCP 接入信息

数据库初始化只创建表和索引，不会自动写入示例任务或用户画像。实际记录由 MCP 工具 `add_task`、`update_user_profile` 等写入；新数据库的云端任务清单和用户画像初始为空。

| 项目 | 值 |
|---|---|
| 服务地址 | `http://<host>:<port>/mcp` |
| 传输协议 | **Streamable HTTP** |
| 入口路径 | `/mcp` |
| 鉴权 | `Authorization: Bearer <MCP_API_KEY>` 或 `X-API-Key` |
| 工具数量 | **16 个**（任务 6 + 记忆 4 + 画像 3 + 情绪 3） |
| 返回结构 | 统一 `{success, data, message, error_code}` |
| 启停 | `python main.py` 启动，`Ctrl+C` 停止；数据已落盘 |

工具清单与参数 Schema 见 [../docs/api_contract.md](../docs/api_contract.md)。

## 目录结构

```
backend/
├── main.py                     # 服务入口：Streamable HTTP + API Key 中间件
├── demo_flow.py                # 本地演示：扮演 AgentArts 走完 16 步
├── server/mcp_server.py        # LingBanFastMCP 实例 + 工具注册 + 统一错误兜底
├── tools/
│   ├── task_tools.py           # 任务 6 个工具
│   ├── memory_tools.py         # 记忆 4 个工具
│   ├── profile_tools.py        # 画像 3 个工具
│   └── emotion_tools.py        # 情绪 3 个工具
├── services/
│   ├── response.py             # 统一返回结构 + 错误码 + 异常翻译
│   ├── task_service.py         # 任务业务与 SQL
│   ├── memory_store.py         # 记忆存储适配层（可换华为 Memory Store）
│   ├── memory_service.py       # 记忆业务
│   ├── profile_service.py      # 画像业务（按 user_id 隔离，支持群体/身份/知识水平）
│   └── emotion_service.py      # 情绪业务（短期、限量、可清除）
├── database/
│   ├── db.py                   # 连接与事务
│   ├── init_db.py              # 建表 + 索引（幂等迁移）
│   └── models.py               # Pydantic 校验模型
├── config/settings.py
├── tests/                      # 74 项自动化测试（内存库）
├── .env.example
└── requirements.txt
```

## 测试

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q -s -p no:cacheprovider
# 74 passed
```

## 常见问题

| 现象 | 原因 | 解决 |
|---|---|---|
| 跑完 `init_db` 没生成库文件 | 用了 `python database\init_db.py` | 改用 `python -m database.init_db` |
| `ModuleNotFoundError: No module named 'database'` | 按路径运行包内文件 | 用 `-m`，且工作目录在 `backend/` |
| 所有请求 401 | `.env` 里 `MCP_API_KEY` 为空 | 填值并重启服务 |
| 平台连不上 | 平台访问不到 `127.0.0.1` | 内网穿透 + `MCP_HOST=0.0.0.0` |
| 工具返回 `INTERNAL_ERROR` | 数据库或存储异常（详情看服务端日志） | 日志里有完整堆栈，接口里**不会**返回 |
| 记忆检索查不到 | 只做关键词匹配 | 换关键词；不要据此断言用户没说过 |

## 数据备份

```powershell
.\.venv\Scripts\python.exe -c "import sqlite3;s=sqlite3.connect('data/lingban.db');d=sqlite3.connect('data/lingban.backup.db');s.backup(d);d.close();print('backup done')"
```
