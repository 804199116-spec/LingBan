# LingBan 灵伴

一个"会记事"的桌面宠物：用自然语言把待办交给它，它帮你记进数据库，在合适的时候提醒你，
并且能记住你的偏好和最近的情绪。

> 当前进度：**第二阶段（长期记忆 / 用户画像 / 情绪状态）后端已完成**，
> 13 个 MCP 工具全部可用，67 项自动化测试通过。

## 三个部分

| 目录 | 负责人 | 内容 | 状态 |
|---|---|---|---|
| `agent/` | 成员 A | 华为云 AgentArts 智能体：系统提示词、工作流、工具调用配置 | 进行中 |
| `frontend/` | 成员 B | PySide6 桌宠窗口、聊天界面、任务面板 | 进行中 |
| `backend/` | 成员 C | MCP Server + SQLite：任务、记忆、画像、情绪 | **阶段二完成** |
| `docs/` | 全员 | 接口文档、数据库说明、架构、测试报告、启动手册 | 随代码更新 |

## 后端能力（13 个 MCP 工具）

| 分组 | 工具 |
|---|---|
| 任务 | `add_task` / `get_tasks` / `complete_task` |
| 长期记忆 | `save_memory` / `search_memory` / `update_memory` / `delete_memory` |
| 用户画像 | `get_user_profile` / `update_user_profile` / `delete_user_profile` |
| 情绪状态 | `save_emotion_state` / `get_recent_emotion` / `clear_emotion_state` |

所有工具返回统一结构：`{success, data, message, error_code}`。

## 快速开始

```powershell
cd backend
.\.venv\Scripts\activate
pip install -r requirements.txt
python -m database.init_db          # 建库/迁移（幂等）
python main.py                      # 启动 MCP 服务，默认 http://127.0.0.1:8000/mcp
```

详细步骤、环境变量、MCP 接入方式见 [backend/README.md](backend/README.md)；
每天怎么启动、怎么联调见 [docs/启动与联调手册.md](docs/启动与联调手册.md)。

## 文档

| 文档 | 说明 |
|---|---|
| [docs/启动与联调手册.md](docs/启动与联调手册.md) | 每天怎么启动、怎么验证连通、故障排查 |
| [backend/README.md](backend/README.md) | 环境变量、MCP 接入信息、目录结构、常见问题 |
| [docs/api_contract.md](docs/api_contract.md) | 13 个工具的接口契约、统一返回结构、示例 |
| [docs/database.md](docs/database.md) | 四张表结构、索引、隔离实现、迁移与备份 |
| [docs/architecture.md](docs/architecture.md) | 整体架构与数据流 |
| [docs/test_report.md](docs/test_report.md) | 67 项测试结果与九项验收对照 |

## 技术栈

- Python 3.11+（开发环境 3.14.7）
- 官方 MCP Python SDK（`mcp` 1.30.0），**Streamable HTTP** 传输
- SQLite（标准库 `sqlite3`，不引 ORM、不引额外依赖）
- Pydantic v2 参数校验 + pydantic-settings 配置管理
- uvicorn + Starlette 承载 HTTP 服务与 API Key 鉴权中间件
