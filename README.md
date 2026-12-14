# LingBan 灵伴

一个“会记事”的桌面宠物：用自然语言管理待办，连接 AgentArts 与 MCP 后端，并保存用户记忆、画像和短期情绪状态。

> 当前集成状态：成员 C 的第二阶段后端能力已保留；成员 B 的 PySide6 桌面端与任务管理界面已集成。后端提供 16 个 MCP 工具，后端 74 项、桌面端 49 项自动化测试分别由 GitHub Actions 验证。

## 项目分工

| 目录 | 负责人 | 内容 |
|---|---|---|
| `agent/` | 成员 A | 华为云 AgentArts 主智能体、工作流、工具调用配置与输出协议 |
| `frontend/` | 成员 B | PySide6 桌宠、聊天窗口、任务管理中心、AgentArts HTTP/SSE 适配 |
| `backend/` | 成员 C | MCP Server、SQLite、任务/记忆/画像/情绪服务、鉴权和用户隔离 |
| `docs/` | 全员 | API 契约、架构、数据库、测试报告、启动与联调手册 |

## 后端 MCP 能力（16 个工具）

| 分组 | 工具 |
|---|---|
| 任务 | `add_task` / `get_tasks` / `complete_task` / `update_task` / `delete_task` / `restore_task` |
| 长期记忆 | `save_memory` / `search_memory` / `update_memory` / `delete_memory` |
| 用户画像 | `get_user_profile` / `update_user_profile` / `delete_user_profile` |
| 情绪状态 | `save_emotion_state` / `get_recent_emotion` / `clear_emotion_state` |

所有工具返回统一结构：`{success, data, message, error_code}`。任务编辑为局部更新；删除是永久删除；恢复会将已完成任务重新设为待完成。所有操作均按 `user_id` 做数据隔离。

## 桌面端能力

- 纸团桌宠、悬浮窗、聊天窗口和四种手动心情状态；AgentArts 回复可通过 mood 协议自动切换表情。
- 任务管理中心：完整清单、状态筛选、优先级、截止时间、预计耗时。
- 远程任务操作：新增、查询、完成、编辑、删除、恢复；编辑/删除/恢复通过 AgentArts 调用对应 MCP 工具。
- 左侧任务概览对相同快照不重复重建，保留选中任务与侧栏滚动位置，避免刷新闪跳。
- 画像按稳定 user_id 独立保存，支持用户群体、具体身份和领域知识水平，供 AgentArts 个性化回答；桌面端提供用户画像编辑与运行时切换入口，切换时清空旧用户的会话和任务快照。
- AgentArts 支持普通 JSON/文本和 SSE 流式响应；任务面板只接受完整的 `get_tasks(status='all')` 快照。

### 桌面端启动（Windows PowerShell）

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install PySide6
.\.venv\Scripts\python.exe -m frontend.main
```

AgentArts 配置见 [frontend/.env.example](frontend/.env.example) 和 [frontend/README.md](frontend/README.md)。不要把 API Key 写入代码、截图或提交记录。

## 后端启动（Windows PowerShell）

```powershell
cd backend
.\.venv\Scripts\activate
pip install -r requirements.txt
python -m database.init_db
python main.py
```

默认 MCP 入口：`http://127.0.0.1:8000/mcp`。详细配置见 [backend/README.md](backend/README.md) 与 [docs/启动与联调手册.md](docs/启动与联调手册.md)。

## 自动化测试

桌面端：

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
Push-Location frontend
python -m unittest discover -s tests -v
Pop-Location
Remove-Item Env:QT_QPA_PLATFORM
```

后端：

```powershell
cd backend
python -m pytest tests -q -s -p no:cacheprovider
```

GitHub Actions 分别运行前端与后端回归。测试结果以 PR 对应 commit 的 checks 为准。

## 关键文档

| 文档 | 说明 |
|---|---|
| [docs/api_contract.md](docs/api_contract.md) | 16 个 MCP 工具的参数、返回结构与错误约定 |
| [docs/architecture.md](docs/architecture.md) | 前端、AgentArts、MCP 后端和数据库的数据流 |
| [docs/database.md](docs/database.md) | SQLite 表结构、索引、用户隔离与迁移 |
| [docs/test_report.md](docs/test_report.md) | 后端自动化测试和验收记录 |
| [backend/README.md](backend/README.md) | 后端环境、配置、启动和测试 |
| [frontend/README.md](frontend/README.md) | 桌面端配置、运行、任务操作与验收边界 |
| [agent/README.md](agent/README.md) | AgentArts 配置、MCP 工具绑定和跨端输出协议 |
| [agent/个性化画像与情绪表情协议.md](agent/个性化画像与情绪表情协议.md) | AgentArts 用户画像读取、个性化回答、mood 输出和云端验收说明 |

## 集成边界

GitHub 合并只能更新仓库代码，不能自动修改华为云 AgentArts 控制台中的已部署智能体。后端部署更新后，成员 A 仍需刷新/重新绑定 MCP 工具列表，确认 `update_task`、`delete_task`、`restore_task` 可见，并按 `agent/README.md` 的 task_result 协议返回完整任务快照。
