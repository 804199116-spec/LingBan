# LingBan · AgentArts 端交付物

> 负责角色：AgentArts 配置负责人　最后更新：2026-12-13
> 内容：主 Agent 提示词、5 个工作流的可导入配置、输出协议说明、验收用例。

## 一、这包里有什么

```
prompts/
  prompt_v2_5.md              当前线上提示词（V2.5，含情绪标记协议）
  prompt_v2_1-备份.md         历史版本备份（V2.1）
workflows/
  LingBan-任务规划-协议V1-预览版.jsonl   目标 → 结构化计划 + 可读预览
  LingBan-记忆管理.jsonl                 对话 → 记忆候选
  LingBan-用户画像.jsonl                 对话 → 画像候选
  LingBan-成长复盘.jsonl                 任务+记忆 → 成长报告
  LingBan-主动提醒.jsonl                 后端候选 → 提醒文案
docs/
  agent-端配置说明.md          Agent 配置项、工作流清单、变量与协议
  验收用例.md                  5 组测试输入与预期结果
```

## 二、怎么在 AgentArts 里复现

1. **主 Agent**：新建/打开单智能体 → 把 `prompts/prompt_v2_5.md` 全文粘进提示词 → 模型选 `DeepSeek-V4.1-Flash-1017` → 入参变量加 `user_id`（默认值按环境填）
2. **工作流**：工作流页 → 导入 → 导入 AgentArt DSL → 选 `workflows/*.jsonl` → 导入
   ⚠️ 导入是**按资源匹配更新**，不是新建：文件里的资源 id 会命中环境里同名/同 id 的工作流。在**新环境**导入时请先确认没有同 id 资源，或先改名再导。
3. **绑定**：单智能体配置 → 工作流区块 → `+` → 最多选 **5 个**（平台硬限制）
4. **MCP**：绑定 `LingBan_Task_mcp`，鉴权方式 `API Key / Header / Authorization`

## 三、依赖与边界（很重要）

| 能力 | 依赖 | 当前状态 |
|---|---|---|
| 任务三件套 add/get/complete | MCP 后端 | ✅ 可用（3 工具） |
| 记忆 save/get/update | 后端需合并 `backend-memory-patch` | ⏳ 待后端升级 |
| 画像 create/get/update/delete | 同上 | ⏳ 待后端升级 |
| 计划结构化输出 + 预览 | 无（工作流内 LLM） | ✅ 可用 |
| 主动提醒 | 后端定时调度 + 候选接口 | ⏳ 后端未实现 |

> 记忆/画像工具缺失时，提示词 V2.5 已有降级规则：明确说“功能暂不可用”，不谎称已保存。

## 四、脱敏说明

- 本包**不含任何 API Key / Token**：已用正则扫描 `Bearer ...`、`lb_...`、`sk-...`、`MCP_API_KEY=` 均无命中。
- jsonl 里含华为云 `domain_id` / `project_id` / 模型 `auth_id` 等**账号标识**（不是凭证）。若仓库为公开仓库，建议把这些值替换成占位符后再提交。
- 提示词里演示身份 `u_demo_001` 是演示兜底，**正式上线前必须删除**（V2.2 起明确标注）。

## 五、与其它端的接口

- 计划协议 V1 字段定义见 `docs/agent-端配置说明.md`；前端如需消费结构化计划，可解析工作流输出（当前端输出的是 Markdown 预览）。
- 任务/记忆/画像的 MCP 参数与返回结构，以 `backend-memory-patch/README.md` 为准。
