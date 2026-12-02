# LingBan 灵伴

一个"会记事"的桌面宠物：用自然语言把待办交给它，它帮你记进数据库，并在合适的时候提醒你。

> 当前进度：**第一阶段（后端服务）已完成**。提供基于 MCP 协议的任务管理服务，已被 AgentArts 智能体调用的能力。
> 后续阶段：专注计时、跨会话记忆、个性化成长、主动提醒。

## 三个部分

| 目录 | 负责人 | 内容 | 状态 |
|---|---|---|---|
| `agent/` | 成员 A | 华为云 AgentArts 智能体：系统提示词、工作流、工具调用配置 | 进行中 |
| `frontend/` | 成员 B | PySide6 桌宠窗口、聊天界面、任务面板 | 待开始 |
| `backend/` | 成员 C | MCP Server + SQLite：任务增查完、鉴权、用户隔离 | **第一阶段完成** |
| `docs/` | 全员 | 接口文档、数据库说明、架构、测试报告 | 随代码更新 |

## 快速开始

```powershell
cd backend
.\.venv\Scripts\activate
pip install -r requirements.txt
python -m database.init_db          # 建库
python main.py                      # 启动 MCP 服务，默认 http://127.0.0.1:8000/mcp
```

详细步骤、环境变量、MCP 接入方式见 [backend/README.md](backend/README.md)。

## 文档

| 文档 | 说明 |
|---|---|
| [backend/README.md](backend/README.md) | 后端运行说明、环境变量、MCP 接入信息 |
| [docs/architecture.md](docs/architecture.md) | 整体架构与数据流（前端 → Agent → 后端 → 数据库） |
| [docs/api_contract.md](docs/api_contract.md) | 三个 MCP 工具的完整接口契约与示例 |
| [docs/database.md](docs/database.md) | tasks 表结构、约束、索引、用户隔离实现 |
| [docs/test_report.md](docs/test_report.md) | 第一阶段验收测试报告 |

## 技术栈

- Python 3.11+（开发环境 3.14.7）
- 官方 MCP Python SDK（`mcp` 1.30.0），**Streamable HTTP** 传输
- SQLite（标准库 `sqlite3`，不引额外 ORM）
- Pydantic v2 参数校验 + pydantic-settings 配置管理
- uvicorn + Starlette 承载 HTTP 服务与鉴权中间件
