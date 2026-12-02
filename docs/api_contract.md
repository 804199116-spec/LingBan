# 三个 MCP 工具接口文档

> 本文档中的 Schema 与示例响应**直接从运行中的服务导出**（`tools/list` + `tools/call`），
> 与代码保持一致。对应实现：[tools/task_tools.py](../backend/tools/task_tools.py)。

- 服务地址：`http://<host>:<port>/mcp`
- 传输协议：Streamable HTTP
- 鉴权：`Authorization: Bearer <MCP_API_KEY>`
- 三个工具必须通过 `tools/list` 被发现，通过 `tools/call` 调用

---

## 1. `add_task` —— 创建任务

创建一个任务并写入 SQLite，自动生成 `task_id`、`created_at`，默认状态 `pending`。

### 参数 Schema

```json
{
  "type": "object",
  "properties": {
    "user_id": {
      "type": "string",
      "minLength": 1,
      "description": "用户 ID"
    },
    "title": {
      "type": "string",
      "minLength": 1,
      "description": "任务标题"
    },
    "description": {
      "type": "string",
      "default": "",
      "description": "任务描述，允许为空"
    },
    "priority": {
      "type": "string",
      "enum": ["P0", "P1", "P2"],
      "default": "P1",
      "description": "优先级：P0/P1/P2"
    },
    "deadline": {
      "anyOf": [{ "type": "string" }, { "type": "null" }],
      "default": null,
      "description": "ISO 8601 时间，必须包含时区"
    },
    "estimated_minutes": {
      "anyOf": [
        { "type": "integer", "exclusiveMinimum": 0 },
        { "type": "null" }
      ],
      "default": null,
      "description": "预计耗时（分钟），必须大于 0"
    }
  },
  "required": ["user_id", "title"]
}
```

### 参数说明

| 参数 | 类型 | 必填 | 约束 | 说明 |
|---|---|---|---|---|
| `user_id` | string | 是 | 非空、非空白 | 用户 ID |
| `title` | string | 是 | 非空、非空白 | 任务标题 |
| `description` | string | 否 | — | 默认空字符串 |
| `priority` | string | 否 | `P0` / `P1` / `P2` | 默认 `P1` |
| `deadline` | string \| null | 否 | ISO 8601 **且必须带时区** | 统一转为 `isoformat()` 存储 |
| `estimated_minutes` | integer \| null | 否 | 必须 > 0 | 预计耗时（分钟） |

### 成功返回

```json
{
  "ok": true,
  "message": "任务创建成功",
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
}
```

### 失败返回

非法优先级（`P9`），在参数校验阶段就被拒绝，`isError: true`：

```text
Error executing tool add_task: 1 validation error for add_taskArguments
priority
  Input should be 'P0', 'P1' or 'P2' [type=literal_error, input_value='P9', input_type=str]
```

`deadline` 缺少时区（`2026-12-03T15:00:00`）：

```text
Error executing tool add_task: 1 validation error for TaskCreate
deadline
  Value error, deadline 必须包含时区，例如 2026-12-03T15:00:00+08:00 [type=value_error, input_value='2026-12-03T15:00:00', input_type=str]
```

---

## 2. `get_tasks` —— 查询任务

返回该用户自己的任务，支持按状态过滤。**只能查到 `user_id` 自己的任务。**

### 参数 Schema

```json
{
  "type": "object",
  "properties": {
    "user_id": {
      "type": "string",
      "minLength": 1,
      "description": "用户 ID"
    },
    "status": {
      "type": "string",
      "enum": ["pending", "completed", "all"],
      "default": "all",
      "description": "pending/completed/all，默认 all"
    }
  },
  "required": ["user_id"]
}
```

### 参数说明

| 参数 | 类型 | 必填 | 约束 | 说明 |
|---|---|---|---|---|
| `user_id` | string | 是 | 非空、非空白 | 只返回该用户的任务 |
| `status` | string | 否 | `pending` / `completed` / `all` | 默认 `all` |

### 成功返回

```json
{
  "ok": true,
  "status": "all",
  "count": 1,
  "tasks": [
    {
      "task_id": "task_d4c9cdf340c14a41a6c33f9310cd314c",
      "user_id": "u_001",
      "title": "交实验报告",
      "description": "周三前交给老师",
      "priority": "P1",
      "deadline": "2026-12-03T15:00:00+08:00",
      "estimated_minutes": 90,
      "status": "completed",
      "created_at": "2026-12-02T13:14:27+00:00",
      "completed_at": "2026-12-02T13:14:27+00:00"
    }
  ]
}
```

无任务时返回 `{"ok": true, "status": "all", "count": 0, "tasks": []}`，**不是错误**。

### 排序规则

`P0` 优先 → `P1` → `P2`；同优先级按 `deadline` 升序（无截止时间排最后）；再按 `created_at` 倒序。

### 失败返回

`status` 传 `deleted` 之类的非法值：

```text
Error executing tool get_tasks: 1 validation error for get_tasksArguments
status
  Input should be 'pending', 'completed' or 'all' [type=literal_error, input_value='deleted', input_type=str]
```

---

## 3. `complete_task` —— 完成任务

根据 `user_id` + `task_id` 定位任务，置为 `completed` 并记录 `completed_at`。

### 参数 Schema

```json
{
  "type": "object",
  "properties": {
    "user_id": {
      "type": "string",
      "minLength": 1,
      "description": "用户 ID"
    },
    "task_id": {
      "type": "string",
      "minLength": 1,
      "description": "任务 ID"
    }
  },
  "required": ["user_id", "task_id"]
}
```

### 参数说明

| 参数 | 类型 | 必填 | 约束 | 说明 |
|---|---|---|---|---|
| `user_id` | string | 是 | 非空 | 任务归属校验 |
| `task_id` | string | 是 | 非空 | 任务 ID |

### 成功返回

```json
{
  "ok": true,
  "message": "任务已完成",
  "task": {
    "task_id": "task_d4c9cdf340c14a41a6c33f9310cd314c",
    "user_id": "u_001",
    "title": "交实验报告",
    "description": "周三前交给老师",
    "priority": "P1",
    "deadline": "2026-12-03T15:00:00+08:00",
    "estimated_minutes": 90,
    "status": "completed",
    "created_at": "2026-12-02T13:14:27+00:00",
    "completed_at": "2026-12-02T13:14:27+00:00"
  }
}
```

### 幂等语义

同一任务重复调用**都返回成功**，但 `completed_at` 用 `COALESCE(completed_at, ?)` 保留**第一次**的时间，
不会被后一次覆盖。已实测。

### 失败返回

任务不存在，或属于其他用户（两种情况返回同一句话，避免泄露"别人有这个任务"）：

```text
Error executing tool complete_task: 任务不存在，或者不属于该用户
```

---

## 参数约束与异常处理汇总

| 情况 | 处理方式 | 返回 |
|---|---|---|
| 未带 / 带错 API Key | 中间件拦截，不进入工具 | HTTP `401` `{"error":"unauthorized"}` |
| 工具名不存在 | MCP 协议层处理 | JSON-RPC error |
| 参数类型错、超出 enum、`estimated_minutes <= 0`、`title` 空白 | FastMCP + Pydantic 校验 | `isError: true` + 校验信息 |
| `deadline` 非 ISO 8601 或无时区 | `TaskCreate` 校验器 | `isError: true` + 中文提示 |
| 完成不存在的任务 / 别人的任务 | `rowcount == 0` 判断 | `isError: true` |
| 查询结果为空 | 正常返回 | `count: 0`，不是错误 |

**设计原则**：参数问题在"进门"时用 Pydantic 挡住，业务问题在"干活"时抛 `ValueError`，
两者都以 `isError: true` 返回给智能体，由大模型转成自然语言告诉用户。

## 错误返回示例（完整 JSON-RPC 视角）

```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "result": {
    "content": [
      { "type": "text", "text": "Error executing tool complete_task: 任务不存在，或者不属于该用户" }
    ],
    "isError": true
  }
}
```
