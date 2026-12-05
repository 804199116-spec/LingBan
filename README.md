# LingBan 灵伴

一个"会记事"的桌面宠物：用自然语言把待办交给它，它帮你记进数据库，并在合适的时候提醒你。

> 当前进度：后端 MCP 任务服务已完成；成员 B 已完成桌面端结构修复、任务面板联动和配置驱动的 AgentClient。AgentArts 真实 endpoint、请求体和响应字段仍待成员 A 提供，因此默认仍显示明确的本地演示模式。
> 后续阶段：完成 AgentArts 联调，并由成员 C 补充需要的远程任务工具。

## 三个部分

| 目录 | 负责人 | 内容 | 状态 |
|---|---|---|---|
| `agent/` | 成员 A | 华为云 AgentArts 智能体：系统提示词、工作流、工具调用配置 | 进行中 |
| `frontend/` | 成员 B | PySide6 桌宠窗口、聊天界面、任务面板、AgentClient 适配层 | 桌面端稳定化完成；AgentArts 待配置联调 |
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
