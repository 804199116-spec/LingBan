"""LingBan 自检脚本：一层一层验证"你的服务和调用方之间到底通没通"。

用法（服务必须先启动）：

    # 1) 验证本地
    .\\.venv\\Scripts\\python.exe self_check.py

    # 2) 验证公网隧道（把地址换成 cpolar 给的那个）
    .\\.venv\\Scripts\\python.exe self_check.py --url https://xxxx.r43.cpolar.top/mcp

它检查的层级由下往上：
    ① 配置       .env 里的密钥是否读到了
    ② 鉴权       不带 key / 错 key 是否被拒（401）
    ③ 协议       initialize 是否握手成功，服务名是不是 LingBan
    ④ 发现       tools/list 是否能看到 13 个工具
    ⑤ 调用       tools/call 是否真的执行（记忆保存）
    ⑥ 校验       非法参数是否返回 INVALID_ARGUMENT
    ⑦ 越权       完成别人的任务是否返回 NOT_FOUND
    ⑧ 落库       刚才保存的记忆是否真的写进了 SQLite（仅本地地址可查）
"""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

import httpx

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from config.settings import settings  # noqa: E402

PROTOCOL_VERSION = "2024-11-05"
EXPECTED_TOOLS = {
    "add_task", "get_tasks", "complete_task",
    "save_memory", "search_memory", "update_memory", "delete_memory",
    "get_user_profile", "update_user_profile", "delete_user_profile",
    "save_emotion_state", "get_recent_emotion", "clear_emotion_state",
}

PASS, FAIL, SKIP = "PASS", "FAIL", "SKIP"
results: list[tuple[str, str, str]] = []


def record(name: str, status: str, detail: str = "") -> None:
    results.append((name, status, detail))
    mark = {"PASS": "[ OK ]", "FAIL": "[FAIL]", "SKIP": "[SKIP]"}[status]
    print(f"{mark} {name}" + (f"  →  {detail}" if detail else ""))


def parse_body(response: httpx.Response) -> dict:
    """Streamable HTTP 可能返回 SSE（event: message / data: {...}），也可能是纯 JSON。"""
    text = response.text
    if "text/event-stream" in response.headers.get("content-type", ""):
        for line in text.splitlines():
            if line.startswith("data:"):
                return json.loads(line[5:].strip())
        raise ValueError(f"SSE 响应里没有 data 行：{text[:200]}")
    return json.loads(text)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--url",
        default=f"http://127.0.0.1:{settings.mcp_port}/mcp",
        help="MCP 服务地址，默认本地",
    )
    args = parser.parse_args()
    url = args.url
    key = settings.mcp_api_key
    is_local = "127.0.0.1" in url or "localhost" in url

    print("=" * 72)
    print(f"目标地址：{url}")
    print(f"密钥：{'已配置，长度 ' + str(len(key)) if key else '未配置'}")
    print("=" * 72)

    # ---------------------------------------------------------- ① 配置
    if key and len(key) >= 32:
        record("① 配置：MCP_API_KEY 已读取", PASS, f"长度 {len(key)}")
    else:
        record("① 配置：MCP_API_KEY 已读取", FAIL, "为空或过短，请检查 backend/.env")
        return 1

    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "self-check", "version": "1.0"},
        },
    }
    base_headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}

    try:
        with httpx.Client(timeout=30) as client:
            # ---------------------------------------------------- ② 鉴权
            r = client.post(url, content=b"{}", headers={"Content-Type": "application/json"})
            record("② 鉴权：不带 key 被拒", PASS if r.status_code == 401 else FAIL, f"HTTP {r.status_code}")

            r = client.post(
                url, content=b"{}",
                headers={"Content-Type": "application/json", "Authorization": "Bearer wrong-key"},
            )
            record("② 鉴权：错误 key 被拒", PASS if r.status_code == 401 else FAIL, f"HTTP {r.status_code}")

            # ---------------------------------------------------- ③ 协议
            r = client.post(url, json=body, headers={**base_headers, "Authorization": f"Bearer {key}"})
            if r.status_code != 200:
                record("③ 协议：initialize 握手", FAIL, f"HTTP {r.status_code}，{r.text[:120]}")
                return 1
            payload = parse_body(r)
            server_name = payload.get("result", {}).get("serverInfo", {}).get("name")
            record("③ 协议：initialize 握手", PASS if server_name == "LingBan" else FAIL,
                   f"serverInfo.name = {server_name}")

            session_id = r.headers.get("mcp-session-id")
            record("③ 协议：拿到会话 ID", PASS if session_id else SKIP,
                   (session_id or "无（不阻塞，部分部署为无状态）")[:12] + ("..." if session_id else ""))

            auth = {**base_headers, "Authorization": f"Bearer {key}"}
            if session_id:
                auth["Mcp-Session-Id"] = session_id

            # ---------------------------------------------------- ④ 发现
            r = client.post(url, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, headers=auth)
            names = {t["name"] for t in parse_body(r)["result"]["tools"]}
            missing = EXPECTED_TOOLS - names
            record("④ 发现：tools/list 工具齐全",
                   PASS if not missing else FAIL,
                   f"共 {len(names)} 个" + (f"，缺少 {sorted(missing)}" if missing else "，13 个全在"))

            async_call = lambda name, arguments: client.post(  # noqa: E731
                url,
                json={"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                      "params": {"name": name, "arguments": arguments}},
                headers=auth,
            )

            def call(name: str, arguments: dict) -> dict:
                """调一次工具，并把 MCP 的 result 信封拆开，拿到工具自己返回的结构。"""
                result = parse_body(async_call(name, arguments))["result"]
                structured = result.get("structuredContent")
                if isinstance(structured, dict):
                    return structured
                # 兜底：没有 structuredContent 时，从文本内容里解析
                return json.loads(result["content"][0]["text"])

            # ---------------------------------------------------- ⑤ 调用
            r = call("save_memory", {
                "user_id": "self_check_user",
                "content": "自检脚本写入的一条记忆：用户在准备计算机竞赛",
                "memory_type": "episodic",
                "importance": 0.7,
            })
            memory_ok = r.get("success") is True and r.get("data", {}).get("memory", {}).get("memory_id")
            record("⑤ 调用：save_memory 成功", PASS if memory_ok else FAIL,
                   r.get("data", {}).get("memory", {}).get("memory_id", r.get("message", ""))[:40])

            r = call("get_tasks", {"user_id": "self_check_user"})
            record("⑤ 调用：get_tasks 正常返回", PASS if r.get("success") is True else FAIL,
                   f"count = {r.get('data', {}).get('count')}")

            r = call("get_user_profile", {"user_id": "self_check_user"})
            record("⑤ 调用：get_user_profile 正常返回", PASS if r.get("success") is True else FAIL,
                   f"exists = {r.get('data', {}).get('exists')}")

            # ---------------------------------------------------- ⑥ 校验
            r = call("save_emotion_state", {"user_id": "self_check_user", "emotion": "疲惫"})
            record("⑥ 校验：非法枚举被拒", PASS if r.get("error_code") == "INVALID_ARGUMENT" else FAIL,
                   f"error_code = {r.get('error_code')}")

            r = call("add_task", {"user_id": "self_check_user", "title": "x", "estimated_minutes": 0})
            record("⑥ 校验：耗时 <= 0 被拒", PASS if r.get("error_code") == "INVALID_ARGUMENT" else FAIL,
                   f"error_code = {r.get('error_code')}")

            # ---------------------------------------------------- ⑦ 越权
            r = call("complete_task", {"user_id": "someone_else", "task_id": "task_not_exist"})
            record("⑦ 越权：完成不存在的任务被拒", PASS if r.get("error_code") == "NOT_FOUND" else FAIL,
                   f"error_code = {r.get('error_code')}")

    except httpx.ConnectError:
        record("连接服务", FAIL, "连不上，服务没启动？")
        return 1
    except Exception as exc:  # noqa: BLE001
        record("执行检查", FAIL, f"{type(exc).__name__}: {exc}")
        return 1

    # ---------------------------------------------------------- ⑧ 落库
    if is_local:
        db_path = Path(settings.database_path)
        try:
            connection = sqlite3.connect(db_path)
            rows = connection.execute(
                "SELECT COUNT(*) FROM memories WHERE user_id = 'self_check_user'"
            ).fetchone()[0]
            connection.close()
            record("⑧ 落库：记忆真的写进 SQLite", PASS if rows > 0 else FAIL,
                   f"{db_path.name} 里找到 {rows} 条")
        except Exception as exc:  # noqa: BLE001
            record("⑧ 落库：记忆真的写进 SQLite", FAIL, f"{type(exc).__name__}: {exc}")
    else:
        record("⑧ 落库：本地数据库检查", SKIP, "目标是公网地址，跳过本地查库")

    # ---------------------------------------------------------- 汇总
    passed = sum(1 for _, s, _ in results if s == PASS)
    failed = sum(1 for _, s, _ in results if s == FAIL)
    skipped = sum(1 for _, s, _ in results if s == SKIP)

    print("=" * 72)
    print(f"结果：{passed} 通过 / {failed} 失败 / {skipped} 跳过")
    if failed:
        print("\n失败项排查：")
        print("  401        → 密钥不对，或服务改完 .env 后没重启")
        print("  超时/连不上 → 服务没起，或隧道地址变了")
        print("  404        → 地址结尾少了 /mcp")
        print("  工具缺失    → 后端启动日志里有报错，register_* 没执行完")
        print("=" * 72)
        return 1

    print("全部通过。下一步：")
    if is_local:
        print("  1) 起隧道：cpolar http 8000")
        print("  2) 用公网地址再跑一次：python self_check.py --url https://xxx.cpolar.top/mcp")
        print("  3) 跑业务全流程：python demo_flow.py")
    else:
        print("  把地址和密钥私聊发给 AgentArts 同学，让他配 MCP 服务")
        print("  然后让他截 tools/list 的图（应能看到 13 个工具）")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
