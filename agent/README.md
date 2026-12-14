# LingBan · AgentArts 端交付物

> 负责角色：AgentArts 配置负责人　最后更新：2026-12-13
> 内容：主 Agent 提示词、5 个工作流的可导入配置、输出协议说明、验收用例。

## 一、仓库中的 Agent 交付说明

当前仓库保存 AgentArts 的接口约定与部署说明；主 Agent 提示词和工作流属于华为云 AgentArts 控制台中的云端资源，**并未作为可直接导入的文件提交在本仓库**。

本阶段新增：
- [个性化画像与情绪表情协议](./个性化画像与情绪表情协议.md)：可交给 AgentArts 配置负责人，合并进线上主提示词和工作流输出协议。
- [后端 MCP 接口契约](../docs/api_contract.md)：工具参数、数据隔离与返回结构。

因此，GitHub 更新不会自动修改已部署的 AgentArts 主提示词或工作流；需要配置负责人按新协议更新云端资源。

## 二、怎么在 AgentArts 里复现

1. **主 Agent**：新建/打开单智能体 → 把 `prompts/prompt_v2_5.md` 全文粘进提示词 → 模型选 `DeepSeek-V4.1-Flash-1017` → 入参变量加 `user_id`（默认值按环境填）
2. **工作流**：工作流页 → 导入 → 导入 AgentArt DSL → 选 `workflows/*.jsonl` → 导入
   ⚠️ 导入是**按资源匹配更新**，不是新建：文件里的资源 id 会命中环境里同名/同 id 的工作流。在**新环境**导入时请先确认没有同 id 资源，或先改名再导。
3. **绑定**：单智能体配置 → 工作流区块 → `+` → 最多选 **5 个**（平台硬限制）
4. **MCP**：绑定 `LingBan_Task_mcp`，鉴权方式 `API Key / Header / Authorization`
5. **个性化与情绪**：按 [个性化画像与情绪表情协议](./个性化画像与情绪表情协议.md) 更新主提示词；部署后用两个不同的真实 user_id 验证画像互不串用，并验证普通回复和 task_result 的 mood 输出。

## 三、依赖与边界（很重要）

| 能力 | 依赖 | 当前状态 |
|---|---|---|
| 任务六工具 add/get/complete/update/delete/restore | MCP 后端 | ✅ 仓库已实现（6 工具）；部署后需刷新工具列表 |
| 记忆 save/search/update/delete | MCP 后端第二阶段 | ✅ 已在 main 实现（4 工具） |
| 画像 get/update/delete | MCP 后端第二阶段 | ✅ 已在 main 实现（3 工具） |
| 计划结构化输出 + 预览 | 无（工作流内 LLM） | ✅ 可用 |
| 主动提醒 | 后端定时调度 + 候选接口 | ⏳ 后端未实现 |

> 记忆/画像工具缺失时，提示词 V2.5 已有降级规则：明确说“功能暂不可用”，不谎称已保存。

## 四、脱敏说明

- 本包**不含任何 API Key / Token**：已用正则扫描 `Bearer ...`、`lb_...`、`sk-...`、`MCP_API_KEY=` 均无命中。
- jsonl 里含华为云 `domain_id` / `project_id` / 模型 `auth_id` 等**账号标识**（不是凭证）。若仓库为公开仓库，建议把这些值替换成占位符后再提交。
- 提示词里演示身份 `u_demo_001` 是演示兜底，**正式上线前必须删除**（V2.2 起明确标注）。

## 五、与其它端的接口

- 计划协议 V1 字段定义见 `docs/agent-端配置说明.md`；前端如需消费结构化计划，可解析工作流输出（当前端输出的是 Markdown 预览）。
- 任务/记忆/画像/情绪的 MCP 参数与返回结构，以 [`docs/api_contract.md`](../docs/api_contract.md) 为准。
- 用户画像按 `user_id` 独立存储；当前新增 `user_segment`、`role`、`knowledge_level` 三个可选字段，Agent 应用它们调整解释深度与示例，不应将用户群体当作能力标签。


## 六、桌面端任务操作联调（成员 B）

桌面端任务管理中心的“完成 / 恢复 / 编辑 / 删除”操作会生成带真实 `task_id` 的聊天请求。AgentArts 必须调用对应 MCP 工具，而不是只回复口头确认：

| 桌面端操作 | MCP 工具 | 成功后的下一步 |
|---|---|---|
| 完成 | `complete_task` | 调用 `get_tasks(status="all")` |
| 恢复 | `restore_task` | 调用 `get_tasks(status="all")` |
| 编辑 | `update_task` | 调用 `get_tasks(status="all")` |
| 删除 | `delete_task` | 调用 `get_tasks(status="all")` |

编辑请求中的 `changes` 只包含表单字段；`deadline`、`estimated_minutes` 显式为 `null` 表示清空。删除为永久删除，桌面端已先执行二次确认。

**重要部署步骤：**
1. 将更新后的后端部署到 MCP 服务地址，并重启服务。
2. 在 AgentArts 控制台刷新/重新绑定 `LingBan_Task_mcp`，确认上述三个新工具出现在工具列表中。
3. AgentArts 调用工具时必须使用当前会话的稳定 `user_id`，与前端 `AGENTARTS_USER_ID` 及 MCP 数据中的用户标识保持一致。
4. 每次任务变更成功后，再调用 `get_tasks(status="all")`，并以完整快照输出 `message_type="task_result"`、`assistant_text`、`task_snapshot`。工具失败时不得口头声称成功。
5. 使用 Windows 客户端分别验证完成、恢复、编辑、删除，并检查任务面板和左侧概览同步刷新。

GitHub 仓库无法替代 AgentArts 云端控制台操作；如果工具列表未刷新，桌面端仍能生成操作草稿，但云端操作会因工具不可用而失败。


## 七、个性化画像与自动表情

本仓库已提供前端 mood 解析、后端画像字段扩展，以及桌面端“用户画像 / 切换用户”入口。切换用户时客户端会更换稳定 `user_id`、轮换 session ID，并清空当前窗口旧用户的聊天与任务快照。桌面端支持单独读取当前画像（`get_user_profile`），也支持提交明确填写的字段后更新并回读核实（`update_user_profile` + `get_user_profile`）。

客户端通过请求模板的 `{user_id}` 占位符，将当前身份绑定到 AgentArts 工作流实际定义的入参（例如 `uid`），并同步发送网关身份请求头。AgentArts 必须把可信身份传给所有 MCP 工具；不要从自然语言自行猜测 ID。桌面端切换仅用于开发/演示，生产环境需要可信登录或网关身份映射。

云端 AgentArts 仍需人工更新主提示词，具体指令、示例输出和验收清单见 [个性化画像与情绪表情协议](./个性化画像与情绪表情协议.md)。

前端支持两种输出：
- 普通文本最后一行：`[[mood:calm]]` / `[[mood:normal]]` / `[[mood:happy]]` / `[[mood:excited]]`；
- `message_type="task_result"` JSON：顶层 `mood` 字段，`assistant_text` 不带标记。

前端会从显示文本中移除标记，流式传输时也会暂存不完整标记（包括被拆开的开头括号），避免闪现。结构化计划支持外层 mood 字段或 JSON 后置标记。没有有效 mood 时默认为 `normal`。
