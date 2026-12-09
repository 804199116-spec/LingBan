# LingBan 桌面端（成员 B）

## 当前实现

- PySide6 桌宠悬浮窗、聊天窗口和任务管理面板。
- 本地演示任务保存在 `%LOCALAPPDATA%\\LingBan\\tasks_demo.json`。
- `AgentClient` 通过进程环境变量接入 AgentArts；未配置时明确进入本地演示模式。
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

参照 [`.env.example`](.env.example) 设置进程环境变量。实际部署前必须由成员 A 提供并确认：

1. 完整 POST endpoint。
2. Agent ID、用户 ID 的传递位置。
3. 请求 JSON 模板。
4. 鉴权请求头及前缀。
5. 成功、错误、完整任务快照和流式响应样例。
6. 回复文本字段路径，以及完整任务快照字段路径。

不要将密钥写入代码、提交到 Git 或放入截图。桌面端同时支持普通 JSON/文本响应和 SSE（Content-Type: text/event-stream）。SSE 每个 data: 帧携带 JSON，按 event 字段处理：message 增量输出、plugin_start/plugin_end 工具进度、summary_response.content 最终回复，收到 end 后才正常结束。SSE 模式不依赖 AGENTARTS_RESPONSE_PATH；任务面板仍只接受完整的 get_tasks(status=all) 快照，不会把工具执行步骤当作任务清单。

## 自动化测试

从仓库根目录运行：

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
Push-Location frontend
..\\.venv\\Scripts\\python.exe -m unittest discover -s tests -v
Pop-Location
Remove-Item Env:QT_QPA_PLATFORM
```

当前测试文件共包含 26 个测试用例：

| 测试文件 | 用例数 | 覆盖范围 |
|---|---:|---|
| `test_agent_client.py` | 10 | 配置、模板、JSON/SSE 响应、工具事件、HTTP 错误和密钥脱敏 |
| `test_agent_integration.py` | 6 | 本机模拟 AgentArts、SSE 增量气泡、工具进度、快照更新和异常处理 |
| `test_task_panel.py` | 5 | 演示任务增删改完、持久化和远程只读快照 |
| `test_desktop_startup.py` | 1 | 独立进程启动、任务保存与重启恢复 |
| `test_mascot_geometry.py` | 4 | 方形比例、情绪轮廓一致性、边界和四种表情绘制 |

测试用例数量是根据仓库测试代码统计的，不代表已经在当前执行环境全部通过。提交前必须在 Windows 本机和 GitHub Actions 中实际运行并保存通过记录。

## 纸团形象验收

- 侧边栏宽卡片中的纸团必须水平、垂直居中。
- 主窗口和桌面悬浮宠物使用相同的基础轮廓。
- 身体绘制区域保持正方形，动画只做等比例缩放。
- 放松、平静、开心、激动只改变表情与动作，不改变身体基础轮廓。
- 实际运行时检查四种情绪及不同窗口尺寸；自动化几何测试不能替代人工视觉验收。

## 当前尚待完成

- 成员 A 提供 AgentArts 的正式 endpoint、请求 JSON schema、鉴权配置和测试账号；SSE 事件格式已按其样例实现。
- 与成员 C 的 MCP 服务进行真实端到端验证。
- 在目标 Windows 设备上检查纸团实际效果并留存截图。
- 本地与 GitHub Actions 全部测试通过后，更新验收记录。
