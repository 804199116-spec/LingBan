## 成员 B 桌面端联调信息

`frontend/agent_client.py` 已提供配置驱动的 HTTP 适配层，但仓库目前没有
AgentArts 的实际 endpoint、请求 JSON schema 或响应字段说明。桌面端不会猜测这些
信息；未配置时会明确显示“演示模式 · 待配置 AgentArts”。

请由成员 A 提供以下信息后再进行真实联调：

1. 完整的 POST endpoint（包括所需路径）。
2. Agent ID 的传递位置（请求体字段、路径或请求头）。
3. 请求 JSON schema，以及用户 ID 是否需要传递。
4. 鉴权方式和请求头名称（密钥只通过环境变量注入）。
5. 成功、错误和流式响应格式；若返回 JSON，请提供回复文本字段路径。

配置模板见 [`frontend/.env.example`](../frontend/.env.example)。
