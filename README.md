# LingBan 灵伴

一个"会记事"的桌面宠物：用自然语言把待办交给它，它帮你记进数据库，并在合适的时候提醒你。

> 成员 B 已实现桌宠、聊天、演示任务管理，以及通过 AgentArts 接收任务清单的桌面端适配。真实 AgentArts 服务联调待成员 A 提供部署契约与测试账号。

## 三个部分

| 目录 | 负责人 | 内容 | 状态 |
|---|---|---|---|
| `agent/` | 成员 A | 华为云 AgentArts 智能体：系统提示词、工作流、工具调用配置 | 进行中 |
| `frontend/` | 成员 B | PySide6 桌宠窗口、聊天界面、任务面板、AgentClient 适配层 | 演示任务与双窗口联动已实现；云端回复与任务清单适配已测试，线上待联调 |
| `backend/` | 成员 C | MCP Server + SQLite：任务增查完、鉴权、用户隔离 | **第一阶段完成** |
| `docs/` | 全员 | 接口文档、数据库说明、架构、测试报告 | 随代码更新 |

## 桌面端启动与测试

在仓库根目录使用 Python 3.11+ 创建隔离环境。以下命令适用于 Windows PowerShell。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install PySide6
.\.venv\Scripts\python.exe -m frontend.main
```

双击桌宠打开聊天窗口。未配置 AgentArts 时，任务面板和左侧概览共享本机演示任务，保存位置是 `%LOCALAPPDATA%\LingBan\tasks_demo.json`。配置云端后，聊天通过独立线程请求智能体，任务面板只展示该会话收到的完整清单。面板上的新增、查询和完成操作会准备聊天草稿，由用户确认发送。收到纯文本回复时，界面保留最近一次完整清单。

前端通过进程环境变量配置。请对照 [配置模板](frontend/.env.example) 和 [成员 A 联调清单](agent/README.md) 设置变量。成员 A 需确认部署地址、鉴权、用户与会话标识的传递方式，并提供脱敏的成功、错误、完整清单及流式响应样例。成员 C 目前提供新增、查询和完成工具。远端编辑、删除和恢复仍需成员 C 扩展工具，成员 A 再将其纳入工作流。

桌面测试使用临时演示数据；以下命令从仓库根目录运行。

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
Push-Location frontend
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
Pop-Location
Remove-Item Env:QT_QPA_PLATFORM
```

## 后端启动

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
