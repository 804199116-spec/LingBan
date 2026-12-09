## 成员 B 桌面端联调信息

`frontend/agent_client.py` 已提供配置驱动的 HTTP 适配层，但仓库目前没有
AgentArts 的实际 endpoint、请求 JSON schema 或响应字段说明。桌面端不会猜测这些
信息；未配置时会明确显示“演示模式 · 待配置 AgentArts”。

请由成员 A 提供以下信息后再进行真实联调：

1. 完整的 POST endpoint（包括所需路径）。
2. Agent ID 的传递位置（请求体字段、路径或请求头）。
3. 请求 JSON schema，以及用户 ID 是否需要传递。
4. 鉴权方式和请求头名称（密钥只通过环境变量注入）。
5. 成功、错误和流式响应格式；若返回 JSON，请提供回复文本字段路径。SSE 事件格式已收到并按 data: JSON 帧实现：message、plugin_start、plugin_end、summary_response、end。

配置模板见 [`frontend/.env.example`](../frontend/.env.example)。


### 已确认的 SSE 聊天事件

桌面端在响应 Content-Type: text/event-stream 时解析每个 data: JSON 帧：

- message：单智能体模式读取顶层 content；工作流/多智能体模式读取 data.text；data.text 为 null（例如结束节点）时忽略该事件。
- plugin_start：将 content 显示在聊天窗口状态栏，不新增聊天气泡。
- plugin_end：状态栏显示工具执行完成，等待最终回复。
- summary_response：保存顶层 content 作为最终完整回复；工作流模式还支持 workflow_finished.data.outputs.responseContent。
- end：确认流式响应正常结束；兼容旧版 done 事件。只有收到结束事件后才向界面交付最终回复。

SSE 不需要配置 AGENTARTS_RESPONSE_PATH。此事件样例不包含完整任务快照，因此不会更新任务面板；任务面板仍需单独接收符合 docs/api_contract.md 的完整 get_tasks(status=all) 数据。
