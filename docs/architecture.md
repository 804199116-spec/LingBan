# 整体架构

## 一句话

**桌宠负责"说话和显示"，AgentArts 上的大模型负责"听懂、决定用哪个工具、判断什么值得记"，后端负责"可靠地存、查、改"。**

大模型本身碰不到你的电脑，它只能输出文字。所以后端必须把能力按 MCP 协议包装成工具，
大模型通过 `tools/call` 来"点菜"。

## 组件与职责

| 组件 | 技术 | 职责 | 不负责 |
|---|---|---|---|
| 桌面端 `frontend/` | PySide6 | 桌宠形象、悬浮窗、聊天界面、任务面板 | 不碰数据库、不写业务规则 |
| 智能体 `agent/` | 华为云 AgentArts | 读取当前用户画像与记忆、按用户知识水平组织回答、识别当前对话情绪并输出桌宠 mood | 不存数据 |
| 后端 `backend/` | Python + MCP SDK | MCP 服务、参数校验、业务逻辑、SQLite 读写、鉴权与用户隔离；按 user_id 保存画像/记忆/近期情绪 | 不做对话、不训练情绪模型 |
| 数据库 | SQLite | 任务、记忆、画像、情绪的结构化持久化 | 语义检索（预留 Memory Store） |

## 数据流：一次"我最近在准备什么？"

```
┌──────────────┐   ① 用户说话   ┌───────────────────────┐
│  桌宠前端     │ ─────────────> │  AgentArts 智能体      │
│  (PySide6)   │                │  (大模型 + 系统提示词)  │
└──────────────┘                └───────────┬───────────┘
       ▲                                    │ ② 判定"要回忆"
       │ ⑥ 气泡显示结果                      │   选 search_memory
       │                                    ▼
       │                        ┌───────────────────────┐
       │                        │  MCP 客户端（平台内置） │
       │                        └───────────┬───────────┘
       │                                    │ ③ POST /mcp  tools/call
       │                                    │   Authorization: Bearer <key>
       │                                    ▼
       │                        ┌───────────────────────┐
       │                        │  LingBan 后端          │
       │                        │  main.py               │
       │                        │  ├ API Key 中间件       │
       │                        │  ├ Pydantic 校验        │
       │                        │  ├ services/ 业务逻辑   │
       │                        │  └ 参数化 SQL           │
       │                        └───────────┬───────────┘
       │                                    │ ④ SELECT ... WHERE user_id=?
       │                                    ▼
       │                        ┌───────────────────────┐
       │                        │  SQLite                │
       │                        │  backend/data/*.db     │
       │                        └───────────────────────┘
       │                                    │
       └────────── ⑤ {"success":true,...} ──┘
```

## MCP 协议在此项目中的形态

| MCP 操作 | 何时发生 | 返回什么 |
|---|---|---|
| `initialize` | Agent 首次连接 | `serverInfo.name = "LingBan"`、instructions（含工具分组说明） |
| `tools/list` | Agent 启动 / 需要工具时 | **16 个**工具的 `name` + `description` + `inputSchema` |
| `tools/call` | 大模型决定用某个工具 | 统一结构 `{success, data, message, error_code}` |

关键点：平台不是按 Python 函数名调用的，而是按 `tools/list` 里的 JSON Schema 构造参数。
所以类型注解写清楚（`Literal` → `enum`、`Field(gt=0)` → `exclusiveMinimum`）直接决定模型能不能填对。

## 分层设计

```
main.py                     ← 传输层：HTTP、路径 /mcp、API Key 中间件
  └ server/mcp_server.py    ← 协议层：LingBanFastMCP 实例、工具注册、统一错误兜底
      └ tools/*_tools.py    ← 工具层：参数声明 + Schema（薄，只转交）
          └ services/
              ├ response.py      ← 统一返回结构、错误码、异常翻译
              ├ task_service.py  ← 任务业务与 SQL
              ├ memory_service.py← 记忆业务
              ├ memory_store.py  ← 记忆存储适配层（可换华为 Memory Store）
              ├ profile_service.py← 画像业务（局部更新）
              └ emotion_service.py← 情绪业务（短期、限量、可清除）
              └ database/        ← 连接/事务、DDL、Pydantic 模型
```

分层带来的三个具体好处：

1. **换存储不改业务**：接华为 Memory Store 只改 `get_memory_store()`；
2. **故障隔离**：记忆服务挂了，`add_task` 等任务工具仍可用（有测试覆盖）；
3. **返回结构统一**：`response.py` 一处定义，16 个工具和 MCP 框架的错误兜底共用。

## 安全边界

| 边界 | 机制 |
|---|---|
| 谁能调用服务 | `MCP_API_KEY`，`hmac.compare_digest` 常量时间比较；未配置则一律拒绝 |
| 谁能看哪些数据 | SQL 层强制 `user_id`，越权与不存在返回同一话术（`NOT_FOUND`） |
| 密钥怎么存 | 只在 `.env`（gitignore），`.env.example` 只放占位符，日志不打印完整密钥 |
| 参数合法性 | Pydantic 校验 + DB 层 `CHECK` 双保险 |
| SQL 注入 | 全部参数化查询 |
| 错误信息 | 对外只给稳定 `error_code` + 可读 message，堆栈/SQL/密钥只进服务端日志 |

## 阶段规划

| 阶段 | 内容 | 状态 |
|---|---|---|
| 第一阶段 | 任务增/查/完/改/删/恢复 + MCP 接入 AgentArts + SQLite 持久化 | ✅ 后端完成，待平台联调 |
| 第二阶段 | 长期记忆、用户画像、情绪状态 + 统一返回结构 | ✅ 后端完成 |
| 第三阶段 | 语义检索（Memory Store / 向量）、主动提醒规则、数据统计 | 未开始 |
