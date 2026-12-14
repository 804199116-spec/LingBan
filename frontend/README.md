# LingBan 桌面端（成员 B）

## 当前实现

- PySide6 桌宠悬浮窗、聊天窗口和任务管理中心。
- 本地演示任务保存在 `%LOCALAPPDATA%\\LingBan\\tasks_demo.json`，与远程 AgentArts 任务严格隔离。
- 首次启动本地演示模式时，如果演示文件不存在，会自动创建 2 条示例任务；AgentArts 远程模式不使用这些示例任务，只显示当前 `user_id` 对应的完整云端任务快照。
- `AgentClient` 通过进程环境变量接入 AgentArts；未配置时明确进入本地演示模式。
- 支持普通 JSON/文本响应与 SSE 流式响应；结构化计划只显示为只读预览，不伪装成已入库任务。
- 任务管理中心显示 AgentArts 返回的完整任务快照，统计、筛选和操作状态与同一份数据源保持一致；主窗口提供“同步云端任务”快捷操作，可主动拉取当前用户的完整任务清单。
- 远程任务支持新增、查询、完成、恢复、编辑和删除。编辑使用现有表单，删除需要二次确认；操作通过聊天请求交给 AgentArts 调用 MCP 工具，收到完整任务快照后再刷新界面，不做虚假乐观更新。
- 左侧任务概览在快照未变化时不重建列表；快照变化时保留仍存在的选中任务和侧栏滚动位置，减少闪跳。
- Agent 普通回复末尾的 `[[mood:calm|normal|happy|excited]]`、任务 `task_result` JSON 的顶层 `mood`、计划 JSON 的 mood 均可驱动桌宠自动切换表情。
- 流式传输时会暂存不完整 mood 标记（包括拆开的 `[`），避免标记闪现在聊天气泡；最终文本会移除标记，无效或缺失 mood 默认为 normal。
- 手动切换桌宠心情仍只更新表情和标签，不向聊天记录插入状态消息。
- 桌宠预览和悬浮窗共用同一套等比例纸团轮廓。

## 启动（Windows PowerShell）

在仓库根目录执行：

```powershell
python -m venv .venv
.\\.venv\\Scripts\\python.exe -m pip install PySide6
.\\.venv\\Scripts\\python.exe -m frontend.main
```

未配置 AgentArts 时会显示“本地演示”标识，不会伪装成真实智能体响应。

## AgentArts 配置

配置模板见 [`.env.example`](.env.example)。在启动灵伴的同一个 PowerShell 窗口设置环境变量：

```powershell
$env:AGENTARTS_API_URL = "https://defaultgw-mm4ggzbumf.cn-southwest-2.huaweicloud-agentarts.com/runtimes/agent-arts-7c6148a04be54e038c3e096d7b2e662e/invocations"
$env:AGENTARTS_REQUEST_TEMPLATE_JSON = '{"query":"{message}"}'
$env:AGENTARTS_AUTH_HEADER = "Authorization"
$env:AGENTARTS_AUTH_SCHEME = "Bearer"
$env:AGENTARTS_USER_ID = "u_demo_001"
$secureKey = Read-Host "请输入 AgentArts API Key" -AsSecureString
$env:AGENTARTS_API_KEY = [System.Net.NetworkCredential]::new("", $secureKey).Password
```

不要将密钥写入代码、提交到 Git 或放入截图。AgentArts 的 MCP 工具必须使用与前端配置一致的稳定用户 ID。

### 多用户画像切换

聊天窗口顶部的“用户画像 / 切换用户”可以切换当前稳定 `user_id`，并填写用户群体、岗位、知识水平、学习/工作内容、兴趣、回答偏好和目标。对话框提供“读取当前画像”和“保存并应用”两个操作：读取只调用 `get_user_profile`，不会改写数据；保存只提交明确填写的字段，由 Agent 调用 `update_user_profile` 保存，再调用 `get_user_profile` 核实；留空字段不会覆盖已有画像。切换用户时会轮换 AgentArts session ID，并清除当前窗口旧用户的聊天记录和任务快照，防止不同用户的数据在界面中混用。

当前 LingBan Runtime 的请求体保持 {"query":"{message}"}；桌面端通过 X-Hw-Agentgateway-User-Id 请求头传递稳定身份，并在切换用户时更新该请求头和 session ID。只有当另一个 Runtime 的工作流明确声明 uid/user_id 输入时，才在请求模板中额外添加 {user_id} 占位符。请确保 AgentArts Runtime 将可信网关身份传给主 Agent / MCP 工具。切换仅用于开发和演示；user_id 本身不是登录认证。正式多人使用必须由登录系统或可信网关把已认证用户映射为 user_id，不能允许用户伪造他人 ID。

## 远程任务操作约定

| 操作 | 前端行为 | AgentArts 必须调用 |
|---|---|---|
| 新建 | 打开聊天并准备创建任务草稿 | `add_task` |
| 查询 | 准备查询全部任务的请求 | `get_tasks(status="all")` |
| 完成 | 准备带 task_id 的操作请求 | `complete_task` |
| 恢复 | 准备带 task_id 的操作请求 | `restore_task` |
| 编辑 | 打开表单并提交局部 changes | `update_task` |
| 删除 | 二次确认后准备删除请求 | `delete_task` |

每次成功变更后，AgentArts 都必须再次调用 `get_tasks(status="all")`，并按 `agent/README.md` 的 `task_result` 协议返回完整快照。前端只在收到完整、校验通过的快照后更新列表。操作失败时应明确告知，不得声称已保存。

新增的 `update_task`、`delete_task`、`restore_task` 已写入仓库后端；后端部署更新后，成员 A 需要在 AgentArts 控制台刷新/重新绑定 MCP 工具列表。GitHub 合并不会自动更新云端 AgentArts 配置。

### 一键连接当前 AgentArts Runtime（Windows PowerShell）

在仓库根目录运行：

```powershell
powershell -ExecutionPolicy Bypass -File .\\frontend\\run_agentarts.ps1
```

脚本会先运行前端回归测试，再安全提示输入 API Key（输入时不显示），使用已核实的 Runtime 地址、`u_demo_001` 和 `{"query":"{message}"}` 请求体启动桌面端。API Key 只保存在当前 PowerShell 进程环境中，不写入仓库文件；退出程序后脚本会清除该环境变量。

## 自动化测试

从仓库根目录运行：

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
Push-Location frontend
..\\.venv\\Scripts\\python.exe -m unittest discover -s tests -v
Pop-Location
Remove-Item Env:QT_QPA_PLATFORM
```

当前 GitHub Actions 回归覆盖桌面启动、AgentClient JSON/SSE、普通回复 mood 标记、task_result/计划 mood、流式标记缓冲、自动表情联动、聊天增量气泡、任务快照、远程任务操作、任务概览稳定刷新和桌宠几何绘制。以 PR 最新 commit 的 Actions 结果为准。

## 当前验收边界

- 已有 Windows 桌面运行截图显示 AgentArts 完整任务快照（2 条任务）的任务面板展示。
- GitHub 前端自动化测试使用本机模拟 AgentArts，不包含真实 API Key。
- 远程编辑/删除/恢复需要更新后的 MCP 服务部署，并由成员 A 刷新 AgentArts 工具列表后完成真实云端验收。
- 计划卡片仍为只读预览；计划批量写入任务需要 AgentArts 工作流与后端接口进一步约定。
