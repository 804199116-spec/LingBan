"""本地端到端演示：像 AgentArts 那样调用你的 MCP 服务，把每一步都打印出来。

它不是在"测试"，而是在"扮演平台"：用真实的 MCP 协议（Streamable HTTP）连上你的服务，
走完 initialize → tools/list → tools/call 的完整流程，覆盖阶段一的三个任务工具
和阶段二的记忆 / 画像 / 情绪工具。

用法（需要先启动服务）：
    终端 1： python main.py
    终端 2： python demo_flow.py
"""

import argparse
import asyncio
import json

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from config.settings import settings

USER = "u_001"


def resolve_url(explicit: str | None = None) -> str:
    """决定连哪个地址。

    注意：settings.mcp_host 是**监听**地址，可能是 0.0.0.0；
    0.0.0.0 不能用于**连接**，要换成 127.0.0.1。
    """
    if explicit:
        return explicit
    host = settings.mcp_host
    if host in ("0.0.0.0", "::", ""):
        host = "127.0.0.1"
    return f"http://{host}:{settings.mcp_port}/mcp"


def show(title: str, payload) -> None:
    print("\n" + "=" * 72)
    print(title)
    print("=" * 72)
    print(payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False, indent=2))


async def main(url: str) -> None:
    headers = {"Authorization": f"Bearer {settings.mcp_api_key}"}
    print(f"→ 连接 {url}")
    print(f"→ 使用 Header: Authorization: Bearer {settings.mcp_api_key[:4]}****")

    async with httpx.AsyncClient(headers=headers, timeout=30) as http_client:
        async with streamable_http_client(url, http_client=http_client) as (read, write, _):
            async with ClientSession(read, write) as session:

                async def call(name: str, args: dict) -> dict:
                    result = await session.call_tool(name, args)
                    return json.loads(result.content[0].text)

                # ① 握手
                init = await session.initialize()
                show(
                    "① initialize —— 握手（平台连接服务时自动发生）",
                    {"serverInfo.name": init.serverInfo.name, "protocolVersion": init.protocolVersion},
                )

                # ② 发现工具
                tools = await session.list_tools()
                show(
                    f"② tools/list —— 平台看到 {len(tools.tools)} 个工具",
                    [{"name": t.name, "description": (t.description or "")[:40]} for t in tools.tools],
                )

                # ---------------- 阶段一：任务 ----------------
                created = await call(
                    "add_task",
                    {
                        "user_id": USER,
                        "title": "交实验报告",
                        "description": "周三前交给老师",
                        "priority": "P0",
                        "deadline": "2026-12-20T15:00:00+08:00",
                        "estimated_minutes": 90,
                    },
                )
                show("③ add_task —— 统一返回结构 + 真实 task_id", created)
                task_id = created["data"]["task"]["task_id"]

                show("④ get_tasks(pending)", await call("get_tasks", {"user_id": USER, "status": "pending"}))

                done = await call("complete_task", {"user_id": USER, "task_id": task_id})
                show("⑤ complete_task —— completed_at 有值了", done)

                again = await call("complete_task", {"user_id": USER, "task_id": task_id})
                show(
                    "⑥ 再完成一次 —— 幂等：completed_at 与 ⑤ 相同",
                    {"success": again["success"], "completed_at": again["data"]["task"]["completed_at"]},
                )

                show("⑦ 换 u_002 查询 —— 隔离", await call("get_tasks", {"user_id": "u_002"}))

                # ---------------- 阶段二：长期记忆 ----------------
                saved = await call(
                    "save_memory",
                    {
                        "user_id": USER,
                        "content": "用户正在准备计算机竞赛，目标是进入省赛",
                        "memory_type": "episodic",
                        "importance": 0.8,
                        "source": "conversation",
                    },
                )
                show("⑧ save_memory —— 长期记忆落库", saved)
                memory_id = saved["data"]["memory"]["memory_id"]

                show(
                    "⑨ search_memory('竞赛') —— 关键词检索 + relevance",
                    await call("search_memory", {"user_id": USER, "query": "竞赛", "limit": 5}),
                )

                show(
                    "⑩ update_memory —— 局部更新（importance 不变）",
                    await call("update_memory", {"user_id": USER, "memory_id": memory_id, "content": "用户在为计算机竞赛做冲刺"}),
                )

                # ---------------- 阶段二：用户画像 ----------------
                show(
                    "⑪ update_user_profile —— 局部更新（只传 interests）",
                    await call("update_user_profile", {"user_id": USER, "interests": ["编程", "桌宠"]}),
                )

                show(
                    "⑫ get_user_profile —— 新会话读取最新画像",
                    await call("get_user_profile", {"user_id": USER}),
                )

                # ---------------- 阶段二：情绪状态 ----------------
                show(
                    "⑬ save_emotion_state —— 短期状态",
                    await call(
                        "save_emotion_state",
                        {"user_id": USER, "emotion": "tired", "intensity": 0.6, "confidence": 0.8, "user_need": "emotional_support"},
                    ),
                )

                show(
                    "⑭ get_recent_emotion —— 最近状态 + current",
                    await call("get_recent_emotion", {"user_id": USER, "limit": 5}),
                )

                # ---------------- 错误路径 ----------------
                show(
                    "⑮ 非法枚举 emotion='疲惫' —— 统一错误结构",
                    await call("save_emotion_state", {"user_id": USER, "emotion": "疲惫"}),
                )

                show(
                    "⑯ 越权完成别人的任务 —— NOT_FOUND",
                    await call("complete_task", {"user_id": "u_002", "task_id": task_id}),
                )

    print("\n" + "=" * 72)
    print("全部走完。现在去看 data\\lingban.db：tasks / memories / user_profiles / emotion_states")
    print("=" * 72)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="扮演 AgentArts 走一遍全部工具")
    parser.add_argument(
        "--url",
        default=None,
        help="MCP 地址；默认按 .env 推导（0.0.0.0 会自动换成 127.0.0.1）",
    )
    target = resolve_url(parser.parse_args().url)

    try:
        asyncio.run(main(target))
    except BaseException as exc:  # noqa: BLE001 - 只为了给出人话提示
        text = repr(exc)
        if "ConnectError" in text or "Connect" in text:
            print("\n" + "!" * 72)
            print(f"连不上 {target}")
            print("最常见的原因：服务没启动。请先在另一个终端运行：")
            print("    .\\.venv\\Scripts\\python.exe main.py")
            print("看到 'Uvicorn running on http://0.0.0.0:8000' 再回来跑本脚本。")
            print("!" * 72)
            raise SystemExit(1)
        raise
