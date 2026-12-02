# LingBan 后端（第一阶段）

基于 MCP 协议的任务管理服务。AgentArts 上的智能体通过 `tools/list` 发现三个工具，通过 `tools/call` 调用，
真实读写 SQLite。**不是普通 REST API。**

## 环境要求

- Python 3.11 及以上（当前虚拟环境为 3.14.7）
- 不依赖任何外部数据库，SQLite 文件随项目生成

## 安装

```powershell
cd backend
.\.venv\Scripts\activate
pip install -r requirements.txt
```

## 配置

复制 `.env.example` 为 `.env`，填入自己的值：

| 变量 | 说明 | 默认值 |
|---|---|---|
| `MCP_HOST` | 监听地址。本机调试用 `127.0.0.1`，要让云端/内网穿透访问必须改 `0.0.0.0` | `127.0.0.1` |
| `MCP_PORT` | 监听端口 | `8000` |
| `MCP_API_KEY` | 服务访问密钥。**为空时所有 `/mcp` 请求一律 401** | 空 |

配置文件由 [config/settings.py](config/settings.py) 的 `Settings` 读取，`DATABASE_PATH` 也可用环境变量覆盖
（默认 `backend/data/lingban.db`）。

`.env` 已在 `.gitignore` 中，**不要提交**。`.env.example` 只放占位符。

## 启动

```powershell
# 1) 初始化数据库（幂等，可重复执行）
.\.venv\Scripts\python.exe -m database.init_db
# 成功输出：Database initialized successfully.

# 2) 启动服务（main.py 也会自动建表，这一步可省略）
.\.venv\Scripts\python.exe main.py
# 或
.\.venv\Scripts\python.exe -m uvicorn main:app --host 0.0.0.0 --port 8000
```

> ⚠️ 建库**必须用 `-m` 方式**。直接 `python database\init_db.py` 会因为包导入路径不对而
> `ModuleNotFoundError`，这是最容易踩的坑。

## MCP 接入信息

| 项目 | 值 |
|---|---|
| 服务地址 | `http://<host>:<port>/mcp`（本地即 `http://127.0.0.1:8000/mcp`） |
| 传输协议 | **Streamable HTTP** |
| 入口路径 | `/mcp` |
| 鉴权方式 | 请求头 `Authorization: Bearer <MCP_API_KEY>`，或 `X-API-Key: <MCP_API_KEY>` |
| 支持操作 | `initialize` / `tools/list` / `tools/call` |
| 工具数量 | 3 个：`add_task`、`get_tasks`、`complete_task` |
| 启动 / 关闭 | `python main.py` 启动，`Ctrl+C` 关闭；数据已落盘，重启不丢 |

### 自检命令

```powershell
# 不带 key，应返回 401
curl.exe -i -X POST http://127.0.0.1:8000/mcp -H "Content-Type: application/json" -d "{}"

# 带 key，应返回 200 和 serverInfo
curl.exe -i -X POST http://127.0.0.1:8000/mcp `
  -H "Authorization: Bearer <你的 MCP_API_KEY>" `
  -H "Content-Type: application/json" `
  -H "Accept: application/json, text/event-stream" `
  -d '{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"initialize\",\"params\":{\"protocolVersion\":\"2024-11-05\",\"capabilities\":{},\"clientInfo\":{\"name\":\"test\",\"version\":\"1.0\"}}}'
```

### 在 AgentArts 上配置

1. 添加"MCP 服务"类型的工具，填服务地址 `https://<你的公网地址>/mcp`。
2. 传输协议选 **Streamable HTTP**（不要选 SSE）。
3. 认证方式选自定义 Header，值填 `Bearer <MCP_API_KEY>`。
4. 保存后平台会调用 `tools/list`，应能看到 3 个工具。

> ⚠️ AgentArts 在云端，**访问不到 `127.0.0.1`**。本地开发需要内网穿透（cpolar / 花生壳 / frp），
> 或把服务部署到云服务器；同时 `MCP_HOST` 要改成 `0.0.0.0`。

## 目录结构

```
backend/
├── main.py                  # 服务入口：Streamable HTTP + API Key 中间件
├── server/mcp_server.py     # FastMCP 实例与工具注册
├── tools/task_tools.py      # 三个 MCP 工具的参数声明（Schema 来源）
├── services/task_service.py # 业务逻辑与全部 SQL（参数化）
├── database/
│   ├── db.py                # 连接管理与事务
│   ├── init_db.py           # 建表 + 索引（幂等）
│   └── models.py            # Pydantic 校验模型
├── config/settings.py       # 环境变量配置
├── tests/test_smoke.py      # 15 项验收测试（内存库，不污染真实数据）
├── .env.example
└── requirements.txt
```

## 测试

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q -s -p no:cacheprovider
# 15 passed
```

测试全部跑在内存 SQLite 上，不会改动 `data/lingban.db`。

## 常见问题

| 现象 | 原因 | 解决 |
|---|---|---|
| 跑完 `init_db` 没生成 `data/lingban.db`、也没报错 | 用了 `python database\init_db.py` | 改用 `python -m database.init_db` |
| `ModuleNotFoundError: No module named 'database'` | 按路径直接运行包内文件 | 用 `-m` 方式，且工作目录在 `backend/` |
| 所有请求都返回 401 | `.env` 里 `MCP_API_KEY` 为空 | 填一个值，重启服务 |
| 平台提示连不上服务 | 平台访问不到 `127.0.0.1` | 内网穿透 + `MCP_HOST=0.0.0.0` |
