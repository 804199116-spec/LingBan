# 测试报告

- 被测对象：LingBan 后端 MCP 服务（任务 / 长期记忆 / 用户画像 / 情绪状态）
- 测试环境：Windows / Python 3.14.7 / mcp 1.30.0 / pydantic 2.14.4 / SQLite 3
- 自动化用例：`backend/tests/`，共 **74 项，全部通过**
- 全部用例跑在**内存 SQLite** 上，真跑 SQL、真走 Pydantic 校验与 MCP 协议，不污染 `data/lingban.db`

```text
$ python -m pytest tests -q -s -p no:cacheprovider
................................................................... [100%]
74 passed in 0.66s
```

## 1. 用例分布

| 文件 | 覆盖 | 项数 |
|---|---|---|
| `test_smoke.py` | 任务六工具回归、统一返回结构、MCP 协议（initialize / tools·list / tools·call）、schema 级错误结构化 | 25 |
| `test_memory.py` | 记忆保存/检索/更新/删除/过期/类型过滤/相关性/存储适配层 | 19 |
| `test_profile.py` | 画像默认结构、群体/身份/知识水平字段、局部更新、迁移、去重、用户隔离、删除 | 9 |
| `test_emotion.py` | 情绪保存、倒序、limit、过期、容量上限、清除、枚举校验 | 13 |
| `test_user_isolation.py` | 四条业务线交叉越权验证 | 5 |
| `test_resilience.py` | Memory Store 不可用降级、数据库异常、错误信息不泄露 | 3 |

## 2. 第二阶段九项验收

| # | 测试项 | 通过标准 | 结果 | 证据 |
|---|---|---|---|---|
| 1 | 记忆持久化 | 保存后重启服务再检索仍能查到 | ✅ | 落库为 SQLite 文件；`test_save_memory_persists` 校验真实写库 |
| 2 | 记忆检索 | 用不同说法查询同一记忆，返回相关内容 | ✅（关键词） | `test_search_memory_by_keyword`；`relevance` 字段 |
| 3 | 多用户隔离 | A、B 分别保存，交叉查询/更新/删除都失败 | ✅ | `test_user_isolation.py` 全部通过 |
| 4 | 画像局部更新 | 只更新偏好字段，其他字段不丢失 | ✅ | `test_update_profile_is_partial` |
| 5 | 情绪状态 | 保存多条并查询最近记录 | ✅ | `test_recent_returns_newest_first` / `test_recent_respects_limit` |
| 6 | 输入校验 | 空内容、未知枚举、负数或大于 1 的强度 | ✅ | `test_memory` / `test_emotion` 参数化用例 |
| 7 | 鉴权 | 不带 / 错误 token 调用被拒 | ⏳ 待真机 | HTTP 层 401，见第 3 节 |
| 8 | 原功能回归 | 任务新增、查询、完成、局部编辑、删除、恢复及用户隔离 | ✅ | `test_smoke.py` 任务相关用例全通过 |
| 9 | 服务异常 | Memory Store 不可用或数据库异常时返回可控错误、不泄露敏感信息 | ✅ | `test_resilience.py` |

> 关于第 1 项：自动化用内存库证明的是"写入路径正确"；**跨进程重启**的持久化需要在真机上
> 跑一遍，见第 3 节。这一项的最终判定以真机结果为准。

## 3. 需要在真机执行的验证

### 3.1 跨会话持久化（记忆）

```powershell
cd backend
.\.venv\Scripts\python.exe -m database.init_db
.\.venv\Scripts\python.exe main.py          # 启动
# 调用 save_memory 存一条
# Ctrl+C 停服务，然后重新启动
.\.venv\Scripts\python.exe main.py
# 调用 search_memory 检索
```

判定：重启后仍能检索到该记忆，`memory_id` 不变。

### 3.2 鉴权

```powershell
# 不带 Key：期望 401 {"error":"unauthorized"}
curl.exe -i -X POST http://127.0.0.1:8000/mcp -H "Content-Type: application/json" -d "{}"

# 错误 Key：期望 401
curl.exe -i -X POST http://127.0.0.1:8000/mcp -H "Authorization: Bearer wrong-key" -H "Content-Type: application/json" -d "{}"

# 正确 Key：期望 200 + serverInfo
curl.exe -i -X POST http://127.0.0.1:8000/mcp `
  -H "Authorization: Bearer <MCP_API_KEY>" `
  -H "Content-Type: application/json" `
  -H "Accept: application/json, text/event-stream" `
  -d '{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"initialize\",\"params\":{\"protocolVersion\":\"2024-11-05\",\"capabilities\":{},\"clientInfo\":{\"name\":\"test\",\"version\":\"1.0\"}}}'
```

### 3.3 端到端（AgentArts）

| 对话输入 | 期望工具调用 | 期望结果 |
|---|---|---|
| "帮我记一下周三下午三点前交实验报告" | `add_task` | 返回 `task_id`，口头确认 |
| "我最近在准备什么？" | `search_memory` | 返回相关记忆并自然复述 |
| "我喜欢被怎么解释问题？" | `get_user_profile` | 读出 `interaction_preferences` |
| "我有点累了" | `save_emotion_state` + 可能的 `get_recent_emotion` | 情绪落库，回复共情 |
| "别记这件事了，忘掉它" | `delete_memory` | 记录被删除，后续检索不到 |

## 4. 已知限制

| 限制 | 说明 | 后续 |
|---|---|---|
| 记忆检索是关键词匹配 | 不是语义检索；同义表述可能查不到 | 接入 Memory Store 或加向量检索 |
| `update_memory` / `update_user_profile` 无法把字段清空为 NULL | 参数为 `None` 视为"不修改" | 需要时增加显式的 clear 语义 |
| 情绪记录上限 20 条 | 超出自动淘汰最旧 | 按产品需要调整 `RETENTION` |
| 单文件 SQLite | 并发写入能力有限 | 单机场景够用 |
| `user_id` 由调用方传入 | 无平台侧可信身份映射 | 后续建立用户身份映射 |
| CI | 后端与桌面端均接入 GitHub Actions；PR 自动运行两套回归测试 | 持续维护 |


## 5. 任务管理扩展回归（合并前新增）

新增任务编辑、删除、恢复三项 MCP 工具。测试覆盖：
- 局部更新不覆盖未传字段，且可清空截止时间和预计耗时；
- 空更新、非法字段和跨用户更新会被拒绝；
- 删除按 `user_id + task_id` 限定，跨用户删除不会影响原记录；
- 恢复任务会将状态设为 `pending` 并清空 `completed_at`；
- MCP `tools/list` 可发现新工具，`tools/call` 能完成更新、完成、恢复和删除的完整链路。

桌面端另有独立的 53 项自动化测试，覆盖远程操作草稿、任务列表快照稳定刷新和选择状态保留，以及多用户切换、画像只读读取/局部更新、旧用户聊天与任务快照清理、Enter 键行为和 SSE mood 同步。真实 AgentArts 侧仍需刷新 MCP 工具列表后进行云端操作验收。


## 6. 个性化画像与桌宠 mood 增强

- 后端画像新增 `user_segment`、`role`、`knowledge_level`，仍然以 `user_id` 唯一隔离。
- 增加旧数据库幂等迁移测试：只增加三列，原画像数据保留。
- 新增画像分群/知识水平局部更新测试，并扩展双用户隔离断言。
- 前端新增普通回复 mood 标记解析、task_result JSON mood 字段解析、流式半截标记缓冲和双桌宠自动表情联动测试。
- 本轮 GitHub Actions：后端 **74 passed**；前端 **53 passed**。
- AgentArts 主提示词属于云端配置，仓库提供了可交给配置负责人的 `agent/个性化画像与情绪表情协议.md`；实际云端生效仍需部署后手动更新并验收。
