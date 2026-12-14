# LingBan 桌面端（成员 B）

## 当前实现

- PySide6 桌宠悬浮窗、聊天窗口和任务管理面板。
- 本地演示任务保存在 `%LOCALAPPDATA%\\LingBan\\tasks_demo.json`。
- `AgentClient` 通过进程环境变量接入 AgentArts；未配置时明确进入本地演示模式。
- Agent 返回符合协议的计划 JSON 时，前端将其归一化为三模块只读预览卡片；普通聊天仍显示为普通气泡。
- 手动切换桌宠心情只更新桌宠表情和心情标签，不再向聊天记录插入状态提示。
- 桌面端只在收到通过完整性校验的 `get_tasks(status=all)` 快照后替换远程任务列表。
- 纸团桌宠与聊天窗口预览共用同一套圆润轮廓，并使用正方形绘制区域，避免预览卡片宽度导致横向拉伸。

## 启动（Windows PowerShell）

在仓库根目录执行：

```powershell
python -m venv .venv
.\\.venv\\Scripts\\python.exe -m pip install PySide6
.\\.venv\\Scripts\\python.exe -m frontend.main
```

未配置 AgentArts 时，聊天回复会带有“本地演示”标识，不会伪装成真实智能体响应。

## AgentArts 配置

成员 A 已确认当前运行时调用契约：

- POST endpoint：由 `AGENTARTS_API_URL` 配置，路径中的 `agent-arts-...` 是运行时名称。
- 请求体模板：`{"query":"{message}"}`。
- 请求头：`Content-Type: application/json`、`Authorization: Bearer <API_Key>`。
- 会话头：`X-Hw-Agentarts-Session-Id`，桌面端每次启动自动生成一个 UUID；也可用 `AGENTARTS_SESSION_ID` 覆盖。
- 用户头：`X-Hw-Agentgateway-User-Id`，通过 `AGENTARTS_USER_ID` 设置稳定用户标识。
- 单独提供的 Agent ID UUID 不属于上述请求体；当前运行时调用通过 endpoint 中的运行时名称路由，不会擅自把该 UUID 填入请求体。

PowerShell 示例（在启动灵伴的同一个窗口执行）：

```powershell
$env:AGENTARTS_API_URL = "https://<gateway>/runtimes/<runtime-name>/invocations"
$env:AGENTARTS_REQUEST_TEMPLATE_JSON = '{"query":"{message}"}'
$env:AGENTARTS_AUTH_HEADER = "Authorization"
$env:AGENTARTS_AUTH_SCHEME = "Bearer"
$env:AGENTARTS_USER_ID = "lingban-member-b-test"
$secureKey = Read-Host "请输入 AgentArts API Key" -AsSecureString
$env:AGENTARTS_API_KEY = [System.Net.NetworkCredential]::new("", $secureKey).Password
```

不要将密钥写入代码、提交到 Git 或放入截图。桌面端同时支持普通 JSON/文本响应和 SSE（Content-Type: text/event-stream）。SSE 每个 data: 帧携带 JSON。单智能体 message 从顶层 content 读取；工作流/多智能体 message 从 data.text 读取，并忽略 text=null 的结束节点；plugin_start/plugin_end 显示工具进度；summary_response.content 或 workflow_finished.data.outputs.responseContent 作为最终回复；收到 end（兼容 done）后才正常结束。SSE 模式不依赖 AGENTARTS_RESPONSE_PATH；任务面板仍只接受完整的 get_tasks(status=all) 快照，不会把工具执行步骤当作任务清单。

注意：AgentArts 运行时调用本身尚未用真实 API Key 完成联调；API Key 需要由项目成员在本机安全配置。任务面板的真实 MCP 数据链路仍需与成员 C 的服务另行验证。

## 自动化测试

从仓库根目录运行：

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
Push-Location frontend
..\\.venv\\Scripts\\python.exe -m unittest discover -s tests -v
Pop-Location
Remove-Item Env:QT_QPA_PLATFORM
```

当前测试文件共包含 33 个测试用例：

| 测试文件 | 用例数 | 覆盖范围 |
|---|---:|---|
| `test_agent_client.py` | 14 | 配置、模板、JSON/SSE 响应、结构化计划、工具事件、HTTP 错误和密钥脱敏 |
| `test_agent_integration.py` | 8 | 本机模拟 AgentArts、SSE 增量气泡、计划卡片、心情切换、工具进度和异常处理 |
| `test_task_panel.py` | 5 | 演示任务增删改完、持久化和远程只读快照 |
| `test_desktop_startup.py` | 1 | 独立进程启动、任务保存与重启恢复 |
| `test_mascot_geometry.py` | 5 | 方形比例、情绪轮廓一致性、边界和四种表情绘制 |

测试用例数量是根据仓库测试代码统计的，不代表已经在当前执行环境全部通过。提交前必须在 Windows 本机和 GitHub Actions 中实际运行并保存通过记录。

## 纸团形象验收

- 侧边栏宽卡片中的纸团必须水平、垂直居中。
- 主窗口和桌面悬浮宠物使用相同的基础轮廓。
- 身体绘制区域保持正方形，动画只做等比例缩放。
- 放松、平静、开心、激动只改变表情与动作，不改变身体基础轮廓。
- 实际运行时检查四种情绪及不同窗口尺寸；自动化几何测试不能替代人工视觉验收。

## 当前尚待完成

- 计划卡片目前只做预览；后端尚未在主分支提供 create_plan / confirm_plan / batch_add_tasks，不能将预览任务伪装成已保存任务。
- 计划卡片要求 AgentArts 最终回复输出约定的 JSON（message_type=plan + content，或直接的 plan 对象）；主分支的 agent/README 当前仍描述工作流输出 Markdown 预览，成员 A 需要统一实际输出协议，否则前端会按普通文本显示。
- 成员 A 提供 AgentArts 的正式 endpoint、请求 JSON schema、鉴权配置和测试账号；SSE 事件格式已按其样例实现。
- 与成员 C 的 MCP 服务进行真实端到端验证。
- 在目标 Windows 设备上检查纸团实际效果并留存截图。
- 本地与 GitHub Actions 全部测试通过后，更新验收记录。
