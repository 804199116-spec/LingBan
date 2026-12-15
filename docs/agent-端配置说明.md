# Agent 端配置说明（当前版本）

> 对应提示词 V2.10　工作流 5 个　MCP 工具 16 个（以仓库 docs/api_contract.md 为准）　更新于 2026-12-15

## 一、主 Agent

| 项 | 值 |
|---|---|
| 名称 | LingBan_1 |
| 模型 | DeepSeek 系列（平台提供） |
| 调度 | ReAct |
| 入参变量 | `user_id`（演示环境默认 `u_demo_001`） |
| MCP 服务 | LingBan_Task_mcp（Streamable HTTP，Header 鉴权；仓库后端 16 工具，部署后刷新列表） |
| 绑定工作流 | 5 个（平台上限）：任务规划、记忆管理、用户画像、成长复盘、主动提醒 |
| 提示词 | `prompts/prompt_v2_10.md` |

## 二、五个工作流

| 工作流 | 输入 | 输出 | 调用时机 |
|---|---|---|---|
| 智能任务规划 | `query` `user_goal` `deadline` `daily_minutes` `user_context` `current_date` | 计划协议 JSON（title / overview / phases / tasks / confirmation_required / clarification_question） | 用户提出长周期目标 |
| 记忆管理 | `query` 等 | 记忆候选 JSON | 对话中出现值得长期保存的信息 |
| 用户画像 | `query` 等 | 画像候选 JSON | 用户表达稳定特征 / 偏好 |
| 成长复盘 | 目标 / 已完成任务 / 历史记忆 | 成长报告 JSON | 用户要求复盘 |
| 主动提醒 | 提醒候选 / 用户上下文 | 提醒文案 JSON | 后端给出待提醒事项时 |

> 原 7 节点「智能任务管理工作流」已不再绑定（意图识别与参数提取职责由主 Agent 提示词覆盖，且 4 个 LLM 串行会明显拖慢响应）。

## 三、MCP 工具（仓库后端 16 个）

| 组 | 工具 | 说明 |
|---|---|---|
| 任务 6 | add_task / get_tasks / complete_task / update_task / delete_task / restore_task | get_tasks 必须 `status="all"` 才能拿到全量快照；修改、删除、恢复后同样回传全量 |
| 记忆 4 | save_memory / search_memory / update_memory / delete_memory | 关键词检索；只存单条提炼内容 |
| 画像 3 | get_user_profile / update_user_profile / delete_user_profile | 字段：user_segment / role / knowledge_level / learning_work / interests / interaction_preferences / goals；update 即 upsert，只传变化字段 |
| 情绪 3 | save_emotion_state / get_recent_emotion / clear_emotion_state | 7 类枚举：joy sadness anxiety anger tired calm uncertain |

统一返回信封：`{success, data, message, error_code}`；`success=true` 才能说“已保存”。

## 四、两条输出协议

### 1) 任务类回复（JSON 信封）

```json
{
  "message_type": "task_result",
  "assistant_text": "给用户看的一句话",
  "mood": "calm",
  "task_snapshot": {
    "success": true,
    "data": { "status": "all", "count": 3, "tasks": [ /* 每条含 task_id, user_id, title, status, priority 等 */ ] },
    "message": "操作成功",
    "error_code": null
  }
}
```

- 只输出这个 JSON，不要代码围栏，不要前后解释。
- 操作顺序：先 add_task / complete_task，全部完成后调用一次 get_tasks(status="all")，再原样回传。
- 用户确认前不得创建任务；无上下文时要求重发目标。
- 前端解析规则：取 SSE `content` 拼接 → 折叠重复 → `JSON.parse` → `task_snapshot.data.tasks`。

### 2) 计划类回复（计划协议 JSON）

由规划工作流输出，主 Agent **原样输出**（不加围栏/说明）：

```json
{
  "plan_id": "plan_xxxxxxxx",
  "plan_type": "study",
  "title": "…",
  "overview": {"goal": "…", "start_date": "…", "end_date": "…", "daily_minutes": 90, "total_minutes": 630, "assumptions": ["…"]},
  "phases": [{"phase_id": "phase_1", "name": "…", "start_date": "…", "end_date": "…", "goal": "…", "topics": ["…"]}],
  "tasks": [{"task_id": null, "title": "…", "description": "…", "priority": "P1", "deadline": "2026-12-18T22:00:00+08:00", "estimated_minutes": 90, "phase_id": "phase_1", "status": "pending"}],
  "confirmation_required": true,
  "clarification_question": "…"
}
```

前端用 `parse_plan_message()` 识别并渲染计划卡片；纯文本/闲聊不受影响。

## 五、情绪设计（三层，映射见下）

| 层 | 负责什么 | 当前状态 |
|---|---|---|
| 表达 | 桌宠四态：calm 放松 / normal 平静 / happy 开心 / excited 激动 | 前端已实现 |
| 感知 | 主 Agent 每轮判断语气与内容；7 类枚举 + 强度 + 置信度；写入后端短期状态 | 已实现（标记 `[[mood:...]]` 与信封 `mood` 字段） |
| 服务调整 | 累时放缓不催；没完成时先分析再调计划；提醒节奏与强度 | 对话层已做，任务重排策略在收敛 |

| 情境 | 桌宠 mood |
|---|---|
| 中性问答、无明显情绪 | normal |
| 疲惫、焦虑、沮丧、生气 | calm |
| 取得进展、表达开心、普通庆祝 | happy |
| 明确重大喜讯、强烈兴奋 | excited |

约定：

- 即时情绪只影响本轮；短期记录带 `expires_at`，可 `clear_emotion_state` 清除；一句“今天很累”不成为长期标签。
- 只有反复出现且用户同意，才进入长期趋势（供复盘与提醒参考）。
- 判断拿不准时用 `normal`，不替用户下结论；不做心理诊断。
- 负面情绪（疲惫 / 焦虑 / 沮丧 / 生气）映射为 `calm` 温和陪伴，不映射成愤怒；不因单个标点切 `excited`。
- 非任务类回复末尾输出 `[[mood:calm|normal|happy|excited]]`；任务类与计划类回复不带该标记（任务用 `mood` 字段）。

## 六、路由规则（提示词内置）

| 用户意图 | 处理 |
|---|---|
| 普通对话 | 直接回复，不调工具 |
| 查待办 / 完成任务 | get_tasks / complete_task，不绕工作流 |
| 单条任务 | add_task |
| 长周期目标 | 规划工作流 → 计划卡片 → 用户确认后逐条 add_task → get_tasks(all) → task_result |
| 记忆 / 画像 | 对应工具；缺工具时如实说明 |
| 复盘 | 成长复盘工作流，输入来自真实任务与记忆 |
| 情绪 | 按语气判断并保存；必要时读取近期记录；用户要求可清除 |

## 七、已知限制

- MCP 走 cpolar 免费隧道，重启换域名；每次换地址要改平台 MCP 并重新发布 Agent。
- 规划工作流两次 LLM 调用（拆解 + 校验），实测单次规划 30 到 130 秒；客户端超时建议 ≥180 秒。
- 平台编辑器偶发不渲染/保存失败，改提示词后可用“重新加载再核对标题头”验证。
- 工作流导入按 id 覆盖；跨环境导入前先确认没有同 id 资源。
- 情绪驱动任务调整尚未自动执行（需用户确认后重跑规划）。
