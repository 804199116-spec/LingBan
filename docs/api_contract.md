# MCP 工具接口文档（第二阶段）

> 本文档的 Schema 与示例**从运行中的服务导出**（`tools/list` + `tools/call`），与代码一致。
> 对应实现：[tools/](../backend/tools/)。最后更新：2026-12-12。

## 总览

| 项目 | 值 |
|---|---|
| 服务地址 | `http://<host>:<port>/mcp` |
| 传输协议 | Streamable HTTP |
| 鉴权 | `Authorization: Bearer <MCP_API_KEY>`（或 `X-API-Key`） |
| 工具数量 | **16 个**：任务 6 + 记忆 4 + 画像 3 + 情绪 3 |
| 调用方 | AgentArts 智能体（业务逻辑由它决定何时调用） |

## 统一返回结构

**所有工具、无论成功失败，都返回同一个形状**：

```json
// 成功
{ "success": true,  "data": { }, "message": "操作成功", "error_code": null }

// 失败
{ "success": false, "data": null, "message": "任务不存在，或者不属于该用户", "error_code": "NOT_FOUND" }
```

| error_code | 含义 | 典型场景 |
|---|---|---|
| `INVALID_ARGUMENT` | 参数不合法 | 优先级不是 P0/P1/P2、deadline 缺时区、情绪不在枚举内 |
| `NOT_FOUND` | 记录不存在或不属于该用户 | 完成别人的任务、改别人的记忆 |
| `UNAUTHORIZED` | 未授权 | 缺 API Key / Key 错误（HTTP 401，见下） |
| `CONFLICT` | 资源冲突 | 预留 |
| `INTERNAL_ERROR` | 服务内部错误 | 数据库或存储不可用；**不会返回堆栈和密钥** |

> 说明：参数在进入工具前由 inputSchema 校验，校验失败同样会被翻译成上表结构，
> 因此调用方**只需要解析一种形状**。
> 鉴权失败发生在 HTTP 层，返回 `401 {"error":"unauthorized"}`，不会进入 MCP 业务层。

## 工具清单

| 分组 | 工具 | 用途 |
|---|---|---|
| 任务 | `add_task` / `get_tasks` / `complete_task` / `update_task` / `delete_task` / `restore_task` | 任务新增、查询、完成、局部编辑、删除、恢复 |
| 记忆 | `save_memory` / `search_memory` / `update_memory` / `delete_memory` | 跨会话保存与检索长期记忆 |
| 画像 | `get_user_profile` / `update_user_profile` / `delete_user_profile` | 相对稳定的用户偏好、目标 |
| 情绪 | `save_emotion_state` / `get_recent_emotion` / `clear_emotion_state` | 短期情绪状态 |

---

# 一、任务（阶段一，保持兼容）

## `add_task`

```json
{"properties":{"user_id":{"type":"string","minLength":1,"description":"用户 ID"},"title":{"type":"string","minLength":1,"description":"任务标题"},"description":{"type":"string","default":"","description":"任务描述，允许为空"},"priority":{"type":"string","enum":["P0","P1","P2"],"default":"P1"},"deadline":{"anyOf":[{"type":"string"},{"type":"null"}],"default":null,"description":"ISO 8601 时间，必须包含时区"},"estimated_minutes":{"anyOf":[{"type":"integer","exclusiveMinimum":0},{"type":"null"}],"default":null,"description":"预计耗时（分钟），必须大于 0"}},"required":["user_id","title"],"type":"object"}
```

成功：

```json
{
  "success": true,
  "data": {
    "task": {
      "task_id": "task_d4c9cdf340c14a41a6c33f9310cd314c",
      "user_id": "u_001",
      "title": "交实验报告",
      "description": "周三前交给老师",
      "priority": "P1",
      "deadline": "2026-12-03T15:00:00+08:00",
      "estimated_minutes": 90,
      "status": "pending",
      "created_at": "2026-12-02T13:14:27+00:00",
      "completed_at": null
    }
  },
  "message": "任务创建成功",
  "error_code": null
}
```

失败（非法优先级）：

```json
{"success":false,"data":null,"message":"priority; Input should be 'P0', 'P1' or 'P2'","error_code":"INVALID_ARGUMENT"}
```

## `get_tasks`

```json
{"properties":{"user_id":{"type":"string","minLength":1},"status":{"type":"string","enum":["pending","completed","all"],"default":"all"}},"required":["user_id"],"type":"object"}
```

成功：`data` 为 `{"status":"pending","count":1,"tasks":[...]}`；`count: 0` 是正常结果，不是错误。
排序：`P0 → P1 → P2`，同优先级按 `deadline` 升序，再按创建时间倒序。

## `complete_task`

```json
{"properties":{"user_id":{"type":"string","minLength":1},"task_id":{"type":"string","minLength":1}},"required":["user_id","task_id"],"type":"object"}
```

- 幂等：重复调用都成功，`completed_at` 保留第一次的时间；
- 任务不存在或不属于该用户：`NOT_FOUND`。

## `update_task`

```json
{"properties":{"user_id":{"type":"string","minLength":1},"task_id":{"type":"string","minLength":1},"changes":{"type":"object","additionalProperties":{"anyOf":[{"type":"string"},{"type":"integer"},{"type":"null"}]}}},"required":["user_id","task_id","changes"],"type":"object"}
```

- 仅更新 `changes` 中显式提供的字段：`title`、`description`、`priority`、`deadline`、`estimated_minutes`；
- `deadline: null` 和 `estimated_minutes: null` 表示清空；`description: null` 表示清空为字符串；
- `title` 不能为空，`priority` 只能是 P0/P1/P2；未知字段、空 changes 均返回 `INVALID_ARGUMENT`；
- 任务不存在或不属于该用户：`NOT_FOUND`。

## `delete_task`

```json
{"properties":{"user_id":{"type":"string","minLength":1},"task_id":{"type":"string","minLength":1}},"required":["user_id","task_id"],"type":"object"}
```

永久删除当前用户的指定任务，成功返回 `data = {"task_id":"task_...","deleted":true}`。删除不可撤销，桌面端必须先二次确认。

## `restore_task`

```json
{"properties":{"user_id":{"type":"string","minLength":1},"task_id":{"type":"string","minLength":1}},"required":["user_id","task_id"],"type":"object"}
```

将任务恢复为 `pending`，同时清空 `completed_at`；重复调用幂等。任务不存在或不属于该用户：`NOT_FOUND`。

---

# 二、长期记忆

## `save_memory`

```json
{"properties":{"user_id":{"type":"string","minLength":1},"content":{"type":"string","minLength":1,"maxLength":2000},"memory_type":{"type":"string","enum":["summary","semantic","preference","episodic"],"default":"episodic"},"importance":{"type":"number","minimum":0,"maximum":1,"default":0.5},"source":{"type":"string","maxLength":100,"default":"conversation"},"expires_at":{"anyOf":[{"type":"string"},{"type":"null"}],"default":null,"description":"ISO 8601 带时区"}},"required":["user_id","content"],"type":"object"}
```

成功（真实输出）：

```json
{
  "success": true,
  "data": {
    "memory": {
      "memory_id": "mem_6afc233493db45f9a7431aa85c0e5897",
      "user_id": "u_001",
      "content": "用户正在准备计算机竞赛",
      "memory_type": "episodic",
      "importance": 0.8,
      "source": "conversation",
      "created_at": "2026-12-12T14:33:18+00:00",
      "updated_at": "2026-12-12T14:33:18+00:00",
      "expires_at": null
    }
  },
  "message": "记忆已保存",
  "error_code": null
}
```

> 约定：不要保存整段聊天原文，只保存**提炼后的单条明确内容**。

## `search_memory`

```json
{"properties":{"user_id":{"type":"string","minLength":1},"query":{"anyOf":[{"type":"string"},{"type":"null"}],"default":null,"description":"关键词，空格分隔"},"memory_type":{"anyOf":[{"enum":["summary","semantic","preference","episodic"],"type":"string"},{"type":"null"}],"default":null},"limit":{"type":"integer","minimum":1,"maximum":50,"default":5}},"required":["user_id"],"type":"object"}
```

成功（真实输出）：

```json
{
  "success": true,
  "data": {
    "count": 1,
    "memories": [
      {
        "memory_id": "mem_6afc233493db45f9a7431aa85c0e5897",
        "content": "用户正在准备计算机竞赛",
        "memory_type": "episodic",
        "importance": 0.8,
        "source": "conversation",
        "created_at": "2026-12-12T14:33:18+00:00",
        "updated_at": "2026-12-12T14:33:18+00:00",
        "expires_at": null,
        "relevance": 1.0
      }
    ],
    "retrieval": "keyword",
    "query": "竞赛"
  },
  "message": "操作成功",
  "error_code": null
}
```

**能力边界（必须让 AgentArts 知道）**：
- 当前是**关键词匹配**（`retrieval: "keyword"`），不是语义/向量检索；
- 查不到 ≠ 用户没提过，不要据此断言；
- `relevance` 是命中的关键词比例（0~1），无 `query` 时为 `null`；
- 已过期的记忆不会返回。

## `update_memory`

```json
{"properties":{"user_id":{"type":"string","minLength":1},"memory_id":{"type":"string","minLength":1},"content":{"anyOf":[{"type":"string","maxLength":2000},{"type":"null"}],"default":null},"memory_type":{"anyOf":[{"enum":["summary","semantic","preference","episodic"],"type":"string"},{"type":"null"}],"default":null},"importance":{"anyOf":[{"type":"number","minimum":0,"maximum":1},{"type":"null"}],"default":null},"source":{"anyOf":[{"type":"string","maxLength":100},{"type":"null"}],"default":null},"expires_at":{"anyOf":[{"type":"string"},{"type":"null"}],"default":null}},"required":["user_id","memory_id"],"type":"object"}
```

- **局部更新**：只改传入的字段，其余保留原值；
- 一个字段都不传 → `INVALID_ARGUMENT`；
- 不存在/不属于该用户 → `NOT_FOUND`。

## `delete_memory`

```json
{"properties":{"user_id":{"type":"string","minLength":1},"memory_id":{"type":"string","minLength":1}},"required":["user_id","memory_id"],"type":"object"}
```

成功：`data = {"memory_id":"mem_...","deleted":true}`；重复删除 → `NOT_FOUND`。

---

# 三、用户画像

## `get_user_profile`

```json
{"properties":{"user_id":{"type":"string","minLength":1}},"required":["user_id"],"type":"object"}
```

无画像时**不是错误**（真实输出）：

```json
{
  "success": true,
  "data": {
    "exists": false,
    "profile": {
      "profile_id": null,
      "user_id": "u_002",
      "user_segment": null,
      "role": null,
      "knowledge_level": null,
      "learning_work": null,
      "interests": [],
      "interaction_preferences": null,
      "goals": null,
      "last_source": null,
      "created_at": null,
      "updated_at": null
    }
  },
  "message": "操作成功",
  "error_code": null
}
```

## `update_user_profile`

```json
{"properties":{"user_id":{"type":"string","minLength":1},"user_segment":{"anyOf":[{"type":"string","maxLength":80},{"type":"null"}],"default":null,"description":"用户群体，仅记录明确自述"},"role":{"anyOf":[{"type":"string","maxLength":120},{"type":"null"}],"default":null,"description":"具体身份或岗位"},"knowledge_level":{"anyOf":[{"type":"string","maxLength":160},{"type":"null"}],"default":null,"description":"领域知识水平"},"learning_work":{"anyOf":[{"type":"string","maxLength":500},{"type":"null"}],"default":null},"interests":{"anyOf":[{"type":"array","items":{"type":"string"}},{"type":"null"}],"default":null,"description":"字符串数组，最多 20 项"},"interaction_preferences":{"anyOf":[{"type":"string","maxLength":500},{"type":"null"}],"default":null},"goals":{"anyOf":[{"type":"string","maxLength":500},{"type":"null"}],"default":null},"source":{"type":"string","maxLength":100,"default":"conversation"}},"required":["user_id"],"type":"object"}
```

成功（真实输出，只传了 interests）：

```json
{
  "success": true,
  "data": {
    "exists": true,
    "profile": {
      "profile_id": "profile_5a147cf29d06440abeef7f6033589c1c",
      "user_id": "u_001",
      "user_segment": "学生",
      "role": "计算机专业学生",
      "knowledge_level": "C++ 初学者",
      "learning_work": null,
      "interests": ["编程", "桌宠"],
      "interaction_preferences": null,
      "goals": null,
      "last_source": "conversation",
      "created_at": "2026-12-12T14:33:18+00:00",
      "updated_at": "2026-12-12T14:33:18+00:00"
    }
  },
  "message": "画像已更新",
  "error_code": null
}
```

- **局部更新**：只传某一字段时，其他画像字段保持原值（已测试）；
- `user_segment`、`role`、`knowledge_level` 用于区分用户群体、具体身份和领域知识水平；均为可选自由文本，分别限制 80/120/160 字；
- 画像始终以 `user_id` 隔离，一个稳定用户 ID 对应一份画像；不同用户不会共享；
- 只保存用户明确表达或确认的信息，不根据年龄、性别、职业等线索擅自推断；
- `interests` 会去重、去空白，最多 20 项；
- 每次成功更新都会刷新 `updated_at` 和 `last_source`。

## `delete_user_profile`

```json
{"properties":{"user_id":{"type":"string","minLength":1}},"required":["user_id"],"type":"object"}
```

仅当用户明确要求清除时调用；无画像 → `NOT_FOUND`。

---

# 四、情绪状态

> 情绪是**短期状态**，不是人格标签，也不是医学诊断。

## `save_emotion_state`

```json
{"properties":{"user_id":{"type":"string","minLength":1},"emotion":{"type":"string","enum":["joy","sadness","anxiety","anger","tired","calm","uncertain"]},"intensity":{"anyOf":[{"type":"number","minimum":0,"maximum":1},{"type":"null"}],"default":null},"confidence":{"anyOf":[{"type":"number","minimum":0,"maximum":1},{"type":"null"}],"default":null},"user_need":{"anyOf":[{"type":"string","maxLength":200},{"type":"null"}],"default":null,"description":"emotional_support/problem_solving/listening/celebration"},"expires_at":{"anyOf":[{"type":"string"},{"type":"null"}],"default":null}},"required":["user_id","emotion"],"type":"object"}
```

成功（真实输出）：

```json
{
  "success": true,
  "data": {
    "emotion": {
      "emotion_id": "emo_ab3a807dc0ef4812805ef0335c155473",
      "user_id": "u_001",
      "emotion": "tired",
      "intensity": 0.6,
      "confidence": 0.8,
      "user_need": "emotional_support",
      "created_at": "2026-12-12T14:33:18+00:00",
      "expires_at": null
    }
  },
  "message": "情绪状态已保存",
  "error_code": null
}
```

失败（用了中文而不是约定枚举）：

```json
{"success":false,"data":null,"message":"emotion; Input should be 'joy', 'sadness', 'anxiety', 'anger', 'tired', 'calm' or 'uncertain'","error_code":"INVALID_ARGUMENT"}
```

## `get_recent_emotion`

```json
{"properties":{"user_id":{"type":"string","minLength":1},"limit":{"type":"integer","minimum":1,"maximum":20,"default":5}},"required":["user_id"],"type":"object"}
```

```json
{
  "success": true,
  "data": {
    "count": 1,
    "emotions": [ { "emotion_id": "emo_...", "emotion": "tired", "intensity": 0.6, "confidence": 0.8, "user_need": "emotional_support", "created_at": "2026-12-12T14:33:18+00:00", "expires_at": null } ],
    "current": { "emotion_id": "emo_...", "emotion": "tired" }
  },
  "message": "操作成功",
  "error_code": null
}
```

- 按时间倒序，`current` 直接取最近一条；
- 不返回已过期记录；无记录时 `count: 0`、`current: null`，不是错误。

## `clear_emotion_state`

```json
{"properties":{"user_id":{"type":"string","minLength":1}},"required":["user_id"],"type":"object"}
```

成功：`data = {"user_id":"u_001","cleared":2}`；没有可清除记录 → `NOT_FOUND`。

---

# 五、参数约束与异常处理汇总

| 情况 | 返回 |
|---|---|
| 未带 / 带错 API Key | HTTP `401 {"error":"unauthorized"}` |
| 工具名不存在 | JSON-RPC error（MCP 协议层） |
| 类型错误、超出 enum、数值越界、空 content/title | `success:false` + `INVALID_ARGUMENT` |
| `deadline` / `expires_at` 非 ISO 8601 或缺时区 | `success:false` + `INVALID_ARGUMENT`，中文提示 |
| 记录不存在或属于其他用户 | `success:false` + `NOT_FOUND`（两种情况不区分，避免泄露存在性） |
| 查询结果为空 | `success:true`，`count: 0` |
| 数据库/存储不可用 | `success:false` + `INTERNAL_ERROR`，不含堆栈、SQL、密钥 |

## AgentArts 侧建议的调用顺序

1. 新会话开始：`get_user_profile` + `get_recent_emotion`（了解用户，不必每次全量）
2. 对话中判断值得记：`save_memory`（单条、明确）
3. 需要回忆：`search_memory`（关键词）；查不到就正常对话，不要断言"你没说过"
4. 用户明显表达偏好/目标：`update_user_profile`（只传变化字段）
5. 情绪分析后：`save_emotion_state`；不要据此固化人格
6. 用户要纠错/删除：`update_memory` / `delete_memory` / `delete_user_profile` / `clear_emotion_state`


---

# 六、AgentArts 个性化与桌宠 mood 输出约定

用户画像以可信 `user_id` 为唯一归属，一个用户 ID 对应一份画像。AgentArts 新会话先调用 `get_user_profile` 和 `get_recent_emotion`；仅在当前问题需要回忆时调用 `search_memory`。所有调用必须使用当前会话同一可信 user_id，不得由模型编造，也不得跨用户复用画像或记忆。

画像扩展字段：
- `user_segment`：学生、教师、职场人士等用户群体；
- `role`：具体身份或岗位；
- `knowledge_level`：相关领域知识水平。

这些字段只用于调整讲解深度、术语和示例；只保存用户明确表达或确认的信息。完整 AgentArts 提示词和输出示例见 [`agent/个性化画像与情绪表情协议.md`](../agent/个性化画像与情绪表情协议.md)。

前端桌宠 mood 与后端用户 emotion 是两套不同枚举：
- 桌宠 mood：`calm / normal / happy / excited`；
- 用户 emotion：`joy / sadness / anxiety / anger / tired / calm / uncertain`。

普通文本回复最后一行使用 `[[mood:calm|normal|happy|excited]]` 中的一个完整标记。任务 JSON `message_type="task_result"` 则在顶层输出 `"mood": "happy"` 等字段，`assistant_text` 不带标记。结构化计划 JSON 可在外层/计划对象提供 mood，或在完整 JSON 之后追加标记。前端会清除普通文本标记，并在流式输出中隐藏不完整标记（包括被拆开的开头括号）；无效或缺失 mood 默认 `normal`。
