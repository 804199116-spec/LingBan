# 第一阶段验收测试报告

- 被测对象：LingBan 后端 MCP 服务（任务 1~5）
- 测试环境：Windows / Python 3.14.7 / mcp 1.30.0 / pydantic 2.14.4 / SQLite 3
- 自动化用例：[backend/tests/test_smoke.py](../backend/tests/test_smoke.py)，共 **15 项，全部通过**
- 说明：自动化用例跑在**内存 SQLite** 上，覆盖 SQL 语义、参数校验和 MCP 协议；
  涉及"落盘"和"监听端口"的项需在真机执行，见第 3 节。

## 1. 自动化测试结果

```text
$ python -m pytest tests -q -s -p no:cacheprovider
...............                                                          [100%]
15 passed in 1.61s
```

| # | 用例 | 验证内容 | 结果 |
|---|---|---|---|
| 1 | `test_add_task_writes_real_row` | `add_task` 真写出一行，`status=pending`、`created_at` 有值、`completed_at` 为 NULL | ✅ |
| 2 | `test_task_id_is_unique` | 两次创建的 `task_id` 不同 | ✅ |
| 3 | `test_get_tasks_supports_three_filters` | `all`/`pending`/`completed` 三种过滤计数正确 | ✅ |
| 4 | `test_user_isolation` | `u_002` 查不到也不能完成 `u_001` 的任务 | ✅ |
| 5 | `test_complete_task_is_idempotent` | 重复完成都成功，`completed_at` 保持第一次的值 | ✅ |
| 6 | `test_complete_unknown_task_raises` | 完成不存在的任务抛错 | ✅ |
| 7-13 | `test_validation_rejects_bad_input`（7 组参数化） | `priority=P9`、`estimated_minutes=0/-30`、`deadline` 无时区、`deadline` 中文、空白 `title`、空 `user_id` 全部被拒 | ✅ |
| 14 | `test_deadline_with_timezone_is_kept` | 合法带时区时间原样保存 | ✅ |
| 15 | `test_mcp_initialize_tools_list_and_call` | `initialize` 返回 `serverInfo.name=LingBan`；`tools/list` 发现 3 个工具且 `priority` 为 `enum["P0","P1","P2"]`；`tools/call` 真建出任务 | ✅ |

## 2. 文档要求的 10 项验收对照

| 测试项目 | 验收要求 | 当前结果 | 证据来源 |
|---|---|---|---|
| MCP 初始化 | `initialize` 正常 | ✅ 通过 | 自动化 #15 |
| 工具发现 | `tools/list` 能发现三个工具 | ✅ 通过 | 自动化 #15 |
| 创建任务 | `add_task` 成功写入数据库 | ✅ 通过 | 自动化 #1 |
| 查询任务 | `get_tasks` 能正确查询 | ✅ 通过 | 自动化 #3 |
| 完成任务 | `complete_task` 能更新状态 | ✅ 通过 | 自动化 #5 |
| 数据持久化 | 重启服务后数据仍存在 | ⏳ **待真机执行** | 见 3.1 |
| 用户隔离 | 用户 A 无法查看、修改用户 B 的任务 | ✅ 通过 | 自动化 #4 |
| 参数校验 | 非法优先级、错误时间格式能正确处理 | ✅ 通过 | 自动化 #7-13 |
| 鉴权测试 | 无效 API Key 无法访问 | ⏳ **待真机执行** | 见 3.2 |
| 重复操作 | 重复完成任务不会造成异常 | ✅ 通过 | 自动化 #5 |
| 端到端测试 | AgentArts 能通过自然语言调用三个工具 | ⏳ **待联调** | 见 3.3 |

## 3. 待在真机 / 平台侧完成的验证

### 3.1 数据持久化

```powershell
cd backend
.\.venv\Scripts\python.exe -m database.init_db
.\.venv\Scripts\python.exe main.py          # 启动
# 用 MCP 调一次 add_task，记下 task_id
# Ctrl+C 关闭服务，然后重新启动
.\.venv\Scripts\python.exe main.py
# 再调 get_tasks，应能查到刚才的任务
```

判定标准：重启后 `data/lingban.db` 文件仍在，`get_tasks` 能返回重启前创建的任务。

### 3.2 鉴权

```powershell
# 不带 Key：期望 401 {"error":"unauthorized"}
curl.exe -i -X POST http://127.0.0.1:8000/mcp -H "Content-Type: application/json" -d "{}"

# 带错误 Key：期望 401
curl.exe -i -X POST http://127.0.0.1:8000/mcp `
  -H "Authorization: Bearer wrong-key" `
  -H "Content-Type: application/json" -d "{}"

# 带正确 Key：期望 200 + serverInfo
curl.exe -i -X POST http://127.0.0.1:8000/mcp `
  -H "Authorization: Bearer <MCP_API_KEY>" `
  -H "Content-Type: application/json" `
  -H "Accept: application/json, text/event-stream" `
  -d '{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"initialize\",\"params\":{\"protocolVersion\":\"2024-11-05\",\"capabilities\":{},\"clientInfo\":{\"name\":\"test\",\"version\":\"1.0\"}}}'
```

### 3.3 AgentArts 端到端

前置条件：后端已通过内网穿透暴露公网地址，且 `MCP_HOST=0.0.0.0`。

| 对话输入 | 期望工具调用 | 期望结果 |
|---|---|---|
| "帮我记一下周三下午三点前交实验报告，大概要一个半小时" | `add_task` | 返回 `task_id`，桌宠口头确认 |
| "我都有哪些待办？" | `get_tasks(status=pending)` | 列出未完成任务，含优先级和截止时间 |
| "实验报告做完了" | `complete_task` | 状态变 `completed`，再次查询不出现在待办中 |

判定标准：三个工具在平台侧都能被自动选中并调用成功，且数据库里能看到对应数据。

## 4. 已知限制

| 限制 | 说明 | 后续处理 |
|---|---|---|
| `user_id` 由大模型自行填写 | 平台侧没有可信身份映射，理论上可能填错或跨用户 | 后续建立用户身份映射，不依赖模型自填 |
| 单文件 SQLite | 并发写入能力有限 | 第一阶段单机够用；多人并发时评估迁移 |
| 无分页 | `get_tasks` 返回全量 | 任务量大时加 `limit` / `offset` |
| 无 CI | 测试靠手动跑 | 后续接入 GitHub Actions |
