import io
import json
import socket
import unittest
from email.message import Message
from unittest.mock import patch
from urllib.error import HTTPError

from agent_client import (
    AgentAuthenticationError,
    AgentClient,
    AgentConfigurationError,
    AgentNetworkError,
    AgentProgress,
    AgentReply,
    AgentNotFoundError,
    AgentPermissionError,
    AgentRateLimitError,
    AgentServerError,
    AgentTimeoutError,
)


class FakeResponse:
    def __init__(self, body=b"ok", content_type="text/plain"):
        self.body = body
        self._stream = io.BytesIO(body)
        self.headers = Message()
        self.headers["Content-Type"] = content_type

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def read(self, size=-1):
        return self._stream.read(size)

    def readline(self, size=-1):
        return self._stream.readline(size)


class FakeOpener:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.request = None
        self.timeout = None

    def open(self, request, timeout):
        self.request = request
        self.timeout = timeout
        if self.error:
            raise self.error
        return self.response


class AgentClientTests(unittest.TestCase):
    def test_client_requires_contract(self):
        client = AgentClient("http://127.0.0.1:1")
        self.assertFalse(client.configured)
        with self.assertRaises(AgentConfigurationError):
            client.send_message("你好")

    def test_client_renders_template_and_normalizes_response(self):
        client = AgentClient(
            "https://agentarts.example.invalid/chat",
            agent_id="agent-1",
            request_template={"message": "{message}", "agent_id": "{agent_id}"},
            response_path="data.reply",
            timeout=2,
        )
        payload = client._render(client.request_template, "帮我记任务", None)
        self.assertEqual(payload, {"message": "帮我记任务", "agent_id": "agent-1"})
        reply = client._normalize_response(json.dumps({"data": {"reply": "已收到"}}))
        self.assertEqual(reply.text, "已收到")

    def test_client_reports_network_error(self):
        client = AgentClient(
            "http://127.0.0.1:1/agent",
            request_template={"message": "{message}"},
            timeout=1,
        )
        with self.assertRaises(AgentNetworkError):
            client.send_message("你好")

    def test_http_errors_are_classified_and_keep_status_code(self):
        cases = {
            400: AgentNetworkError,
            401: AgentAuthenticationError,
            403: AgentPermissionError,
            404: AgentNotFoundError,
            429: AgentRateLimitError,
            500: AgentServerError,
            502: AgentServerError,
            503: AgentServerError,
            504: AgentServerError,
        }
        client = AgentClient(
            "https://agentarts.example.invalid/chat",
            api_key="secret-token",
            request_template={"message": "{message}"},
            response_path="reply",
        )
        for status_code, expected in cases.items():
            with self.subTest(status_code=status_code):
                error = HTTPError(
                    client.endpoint,
                    status_code,
                    "upstream failure",
                    {},
                    io.BytesIO(b'{"token":"secret-token"}'),
                )
                with patch(
                    "agent_client.build_opener",
                    return_value=FakeOpener(error=error),
                ):
                    with self.assertRaises(expected) as raised:
                        client.send_message("hello")
                self.assertEqual(raised.exception.status_code, status_code)

    def test_timeout_and_connection_reset_are_classified(self):
        client = AgentClient(
            "https://agentarts.example.invalid/chat",
            request_template={"message": "{message}"},
            response_path="reply",
        )
        for error in (socket.timeout(), ConnectionResetError("reset")):
            with self.subTest(error=type(error).__name__):
                with patch(
                    "agent_client.build_opener",
                    return_value=FakeOpener(error=error),
                ):
                    expected = AgentTimeoutError if isinstance(error, socket.timeout) else AgentNetworkError
                    with self.assertRaises(expected):
                        client.send_message("hello")

    def test_normal_http_response_and_auth_header(self):
        client = AgentClient(
            "https://agentarts.example.invalid/chat",
            api_key="test-key",
            request_template={"message": "{message}"},
            response_path="reply",
        )
        opener = FakeOpener(FakeResponse('{"reply":"收到"}'.encode(), "application/json"))
        with patch("agent_client.build_opener", return_value=opener):
            reply = client.send_message("hello")
        self.assertEqual(reply.text, "收到")

    def test_agentarts_query_payload_and_runtime_headers(self):
        client = AgentClient(
            "https://agentarts.example.invalid/runtimes/agent-arts-test/invocations",
            api_key="test-key",
            user_id="u_demo_001",
            session_id="session-test-001",
            request_template={"query": "{message}"},
            response_path="reply",
        )
        opener = FakeOpener(
            FakeResponse('{"reply":"收到"}'.encode("utf-8"), "application/json")
        )
        with patch("agent_client.build_opener", return_value=opener):
            reply = client.send_message("查询A12会议室在9:00到10:00的状态")

        self.assertEqual(reply.text, "收到")
        headers = {key.lower(): value for key, value in opener.request.header_items()}
        self.assertEqual(headers["authorization"], "Bearer test-key")
        self.assertEqual(headers["content-type"], "application/json")
        self.assertEqual(headers["x-hw-agentarts-session-id"], "session-test-001")
        self.assertEqual(headers["x-hw-agentgateway-user-id"], "u_demo_001")
        self.assertEqual(
            json.loads(opener.request.data.decode("utf-8")),
            {"query": "查询A12会议室在9:00到10:00的状态"},
        )

    def test_switch_user_rotates_session_and_binds_new_identity(self):
        client = AgentClient(
            "https://agentarts.example.invalid/chat",
            user_id="student_001",
            session_id="old-session",
            request_template={"query": "{message}"},
        )
        old_session = client.session_id
        self.assertTrue(client.switch_user("worker_001"))
        self.assertEqual(client.user_id, "worker_001")
        self.assertNotEqual(client.session_id, old_session)
        self.assertFalse(client.switch_user("worker_001"))
        with self.assertRaises(AgentConfigurationError):
            client.switch_user("invalid user id")

        request, _ = client._build_request("你好")
        self.assertEqual(
            json.loads(request.data.decode("utf-8")),
            {"query": "你好"},
        )
        headers = {key.lower(): value for key, value in request.header_items()}
        self.assertEqual(headers["x-hw-agentgateway-user-id"], "worker_001")

    def test_multi_user_identity_can_use_gateway_header_without_body_field(self):
        client = AgentClient(
            "https://agentarts.example.invalid/chat",
            user_id="student_001",
            request_template={"query": "{message}"},
        )
        request, _ = client._build_request("你好")
        self.assertEqual(
            json.loads(request.data.decode("utf-8")),
            {"query": "你好"},
        )
        headers = {key.lower(): value for key, value in request.header_items()}
        self.assertEqual(headers["x-hw-agentgateway-user-id"], "student_001")

    def test_runtime_can_optionally_bind_user_id_to_a_declared_workflow_input(self):
        client = AgentClient(
            "https://agentarts.example.invalid/chat",
            user_id="student_001",
            request_template={"query": "{message}", "uid": "{user_id}"},
        )
        request, _ = client._build_request("你好")
        self.assertEqual(
            json.loads(request.data.decode("utf-8")),
            {"query": "你好", "uid": "student_001"},
        )

    def test_plain_reply_mood_marker_is_hidden_and_extracted(self):
        client = AgentClient(
            "https://agentarts.example.invalid/chat",
            request_template={"message": "{message}"},
            response_path="answer",
        )
        reply = client._normalize_response(
            json.dumps({"answer": "太棒了，我们继续！[[mood:happy]]"})
        )
        self.assertEqual(reply.text, "太棒了，我们继续！")
        self.assertEqual(reply.mood, "happy")

    def test_task_result_json_mood_field_is_extracted(self):
        task_result = {
            "message_type": "task_result",
            "assistant_text": "任务已更新。",
            "mood": "excited",
            "task_snapshot": {
                "success": True,
                "data": {"status": "all", "count": 0, "tasks": []},
                "message": "操作成功",
                "error_code": None,
            },
        }
        client = AgentClient(
            "https://agentarts.example.invalid/chat",
            request_template={"message": "{message}"},
            response_path="answer",
        )
        reply = client._normalize_response(
            json.dumps({"answer": json.dumps(task_result, ensure_ascii=False)}, ensure_ascii=False)
        )
        self.assertEqual(reply.text, "任务已更新。")
        self.assertEqual(reply.mood, "excited")
        self.assertEqual(reply.tasks, [])

    def test_task_result_accepts_bom_and_fenced_json(self):
        task_result = {
            "message_type": "task_result",
            "assistant_text": "已读取当前画像并返回任务清单。",
            "mood": "happy",
            "task_snapshot": {
                "success": True,
                "data": {"status": "all", "count": 0, "tasks": []},
                "message": "操作成功",
                "error_code": None,
            },
        }
        source = "\ufeff" + "```json\n" + json.dumps(task_result, ensure_ascii=False) + "\n```"
        result = __import__("agent_client").parse_task_result_message(source)
        self.assertEqual(result["text"], "已读取当前画像并返回任务清单。")
        self.assertEqual(result["mood"], "happy")
        self.assertEqual(result["tasks"], [])

    def test_task_result_marker_is_removed_when_json_mood_is_missing(self):
        task_result = {
            "message_type": "task_result",
            "assistant_text": "已帮你完成。[[mood:calm]]",
            "task_snapshot": {
                "success": True,
                "data": {"status": "all", "count": 0, "tasks": []},
                "message": "操作成功",
                "error_code": None,
            },
        }
        result = __import__("agent_client").parse_task_result_message(
            json.dumps(task_result, ensure_ascii=False)
        )
        self.assertEqual(result["text"], "已帮你完成。")
        self.assertEqual(result["mood"], "calm")

    def test_stream_mood_marker_prefix_is_buffered_until_complete(self):
        from agent_client import split_stream_mood_fragment

        visible, pending = split_stream_mood_fragment("回答文本[[mood:ha")
        self.assertEqual(visible, "回答文本")
        self.assertEqual(pending, "[[mood:ha")
        visible, pending = split_stream_mood_fragment(pending + "ppy]]")
        self.assertEqual(visible, "")
        self.assertEqual(pending, "")

        # SSE may split even before the "mood:" prefix is complete.
        visible, pending = split_stream_mood_fragment("另一段回答[")
        self.assertEqual(visible, "另一段回答")
        self.assertEqual(pending, "[")
        visible, pending = split_stream_mood_fragment(pending + "[mood:calm]]")
        self.assertEqual(visible, "")
        self.assertEqual(pending, "")

    def test_plan_json_is_normalized_for_card_rendering(self):
        plan = {
            "plan_id": None,
            "plan_type": "study",
            "title": "高数期末复习计划",
            "overview": {
                "goal": "完成高数系统复习",
                "start_date": "2026-12-13",
                "end_date": "2027-01-11",
                "daily_minutes": 180,
                "total_minutes": 5400,
                "assumptions": ["考试日期待用户确认"],
            },
            "phases": [
                {
                    "phase_id": "phase_1",
                    "name": "基础攻坚",
                    "start_date": "2026-12-13",
                    "end_date": "2026-12-24",
                    "goal": "掌握多元微分学",
                    "topics": ["空间解析几何"],
                }
            ],
            "tasks": [
                {
                    "task_id": None,
                    "title": "整理平面与直线方程",
                    "description": "整理常见方程并完成典型题",
                    "priority": "P1",
                    "deadline": "2026-12-18T22:00:00+08:00",
                    "estimated_minutes": 90,
                    "phase_id": "phase_1",
                    "status": "pending",
                }
            ],
            "confirmation_required": True,
        }
        client = AgentClient(
            "https://agentarts.example.invalid/chat",
            request_template={"message": "{message}"},
            response_path="answer",
        )
        wrapped = {"message_type": "plan", "content": plan}
        reply = client._normalize_response(
            json.dumps({"answer": json.dumps(wrapped, ensure_ascii=False)}, ensure_ascii=False)
        )

        self.assertEqual(reply.plan, plan)
        self.assertEqual(reply.text, "已生成计划，请查看下方计划卡片。")

    def test_plan_json_trailing_mood_marker_is_extracted(self):
        plan = {
            "plan_type": "study",
            "title": "复习计划",
            "overview": {"goal": "完成复习"},
            "phases": [{"name": "基础阶段"}],
            "tasks": [{"title": "整理知识点"}],
        }
        client = AgentClient(
            "https://agentarts.example.invalid/chat",
            request_template={"message": "{message}"},
            response_path="answer",
        )
        wrapped = {"message_type": "plan", "content": plan}
        reply = client._normalize_response(
            json.dumps({
                "answer": json.dumps(wrapped, ensure_ascii=False) + "\n[[mood:happy]]"
            }, ensure_ascii=False)
        )
        self.assertEqual(reply.plan["title"], "复习计划")
        self.assertEqual(reply.mood, "happy")

    def test_sse_summary_response_normalizes_plan_json(self):
        plan = {
            "plan_type": "study",
            "title": "高数期末复习计划",
            "overview": {"goal": "完成复习"},
            "phases": [{"name": "基础攻坚", "topics": ["函数"]}],
            "tasks": [{"title": "整理知识点", "priority": "P1"}],
            "confirmation_required": True,
        }
        content = json.dumps({"message_type": "plan", "content": plan}, ensure_ascii=False)
        events = [
            {"event": "summary_response", "content": content, "role": "assistant"},
            {"event": "end"},
        ]
        body = b"".join(
            ("data: " + json.dumps(event, ensure_ascii=False) + "\n\n").encode("utf-8")
            for event in events
        )
        client = AgentClient(
            "https://agentarts.example.invalid/chat",
            request_template={"message": "{message}"},
        )
        with patch(
            "agent_client.build_opener",
            return_value=FakeOpener(FakeResponse(body, "text/event-stream")),
        ):
            decoded = list(client.iter_reply("帮我制定计划"))

        self.assertIsInstance(decoded[-1], AgentReply)
        self.assertEqual(decoded[-1].plan, plan)
        self.assertEqual(decoded[-1].text, "已生成计划，请查看下方计划卡片。")


    def test_phase_two_task_result_json_response_extracts_full_snapshot(self):
        task = {
            "task_id": "task_001",
            "user_id": "lingban-member-b-test",
            "title": "提交实验报告",
            "description": "周三前提交",
            "priority": "P1",
            "deadline": None,
            "estimated_minutes": 30,
            "status": "pending",
        }
        task_result = {
            "message_type": "task_result",
            "assistant_text": "已经帮你记录任务。",
            "task_snapshot": {
                "success": True,
                "data": {"status": "all", "count": 1, "tasks": [task]},
                "message": "操作成功",
                "error_code": None,
            },
        }
        client = AgentClient(
            "https://agentarts.example.invalid/chat",
            user_id="lingban-member-b-test",
            request_template={"message": "{message}"},
            response_path="answer",
        )

        reply = client._normalize_response(
            json.dumps(
                {"answer": json.dumps(task_result, ensure_ascii=False)},
                ensure_ascii=False,
            )
        )

        self.assertEqual(reply.text, "已经帮你记录任务。")
        self.assertEqual(reply.tasks, [task])
        self.assertEqual(reply.snapshot_warning, "")

    def test_sse_summary_response_extracts_phase_two_task_snapshot(self):
        task = {
            "task_id": "task_002",
            "user_id": "lingban-member-b-test",
            "title": "复习数据结构",
            "description": "",
            "priority": "P2",
            "deadline": None,
            "estimated_minutes": None,
            "status": "pending",
        }
        task_result = {
            "message_type": "task_result",
            "assistant_text": "已把复习任务加入清单。",
            "task_snapshot": {
                "success": True,
                "data": {"status": "all", "count": 1, "tasks": [task]},
                "message": "操作成功",
                "error_code": None,
            },
        }
        events = [
            {
                "event": "summary_response",
                "content": json.dumps(task_result, ensure_ascii=False),
                "role": "assistant",
            },
            {"event": "end"},
        ]
        body = b"".join(
            ("data: " + json.dumps(event, ensure_ascii=False) + "\n\n").encode("utf-8")
            for event in events
        )
        client = AgentClient(
            "https://agentarts.example.invalid/chat",
            user_id="lingban-member-b-test",
            request_template={"message": "{message}", "user_id": "{user_id}"},
        )

        with patch(
            "agent_client.build_opener",
            return_value=FakeOpener(FakeResponse(body, "text/event-stream")),
        ):
            decoded = list(client.iter_reply("帮我查询全部任务"))

        self.assertIsInstance(decoded[-1], AgentReply)
        self.assertEqual(decoded[-1].text, "已把复习任务加入清单。")
        self.assertEqual(decoded[-1].tasks, [task])
        self.assertEqual(decoded[-1].snapshot_warning, "")

    def test_workflow_finished_extracts_phase_two_task_snapshot(self):
        task = {
            "task_id": "task_003",
            "user_id": "lingban-member-b-test",
            "title": "完成课程作业",
            "description": "",
            "priority": "P0",
            "deadline": None,
            "estimated_minutes": 60,
            "status": "completed",
        }
        task_result = {
            "message_type": "task_result",
            "assistant_text": "这项作业已经完成。",
            "task_snapshot": {
                "success": True,
                "data": {"status": "all", "count": 1, "tasks": [task]},
                "message": "操作成功",
                "error_code": None,
            },
        }
        events = [
            {
                "event": "workflow_finished",
                "data": {
                    "status": {"code": 1, "desc": "succeeded"},
                    "outputs": {
                        "responseContent": json.dumps(task_result, ensure_ascii=False)
                    },
                },
            },
            {"event": "end"},
        ]
        body = b"".join(
            ("data: " + json.dumps(event, ensure_ascii=False) + "\n\n").encode("utf-8")
            for event in events
        )
        client = AgentClient(
            "https://agentarts.example.invalid/chat",
            user_id="lingban-member-b-test",
            request_template={"message": "{message}", "user_id": "{user_id}"},
        )

        with patch(
            "agent_client.build_opener",
            return_value=FakeOpener(FakeResponse(body, "text/event-stream")),
        ):
            decoded = list(client.iter_reply("查询任务"))

        self.assertIsInstance(decoded[-1], AgentReply)
        self.assertEqual(decoded[-1].text, "这项作业已经完成。")
        self.assertEqual(decoded[-1].tasks, [task])
        self.assertEqual(decoded[-1].snapshot_warning, "")

    def test_error_logs_and_messages_do_not_include_response_or_secret(self):
        secret = "secret-token"
        error = HTTPError(
            "https://agentarts.example.invalid/chat",
            401,
            f"Authorization: Bearer {secret} Cookie=session-secret",
            {},
            io.BytesIO(f'{{"token":"{secret}"}}'.encode()),
        )
        client = AgentClient(
            error.url,
            api_key=secret,
            request_template={"message": "{message}"},
            response_path="reply",
        )
        with self.assertLogs("agent_client", level="WARNING") as logs:
            with patch("agent_client.build_opener", return_value=FakeOpener(error=error)):
                with self.assertRaises(AgentAuthenticationError) as raised:
                    client.send_message("hello")
        diagnostics = "\n".join(logs.output) + str(raised.exception)
        self.assertNotIn(secret, diagnostics)
        self.assertNotIn("session-secret", diagnostics)
        self.assertNotIn('"token"', diagnostics)
        self.assertIn("401", diagnostics)


    def test_sse_stream_decodes_message_plugin_events_and_final_summary(self):
        client = AgentClient(
            "https://agentarts.example.invalid/chat",
            request_template={"message": "{message}"},
        )
        events = [
            {"event": "message", "content": "你好，", "role": "assistant"},
            {"event": "message", "content": "我是智能助手。", "role": "assistant"},
            {"event": "plugin_start", "content": "正在查询天气..."},
            {"event": "plugin_end", "content": ""},
            {"event": "message", "content": "今天北京天气晴朗，温度25℃。", "role": "assistant"},
            {"event": "summary_response", "content": "你好，我是智能助手。今天北京天气晴朗，温度25℃。", "role": "assistant"},
            {"event": "end"},
        ]
        body = b"".join(
            ("data: " + json.dumps(event, ensure_ascii=False) + "\n\n").encode("utf-8")
            for event in events
        )
        opener = FakeOpener(FakeResponse(body, "text/event-stream; charset=utf-8"))

        with patch("agent_client.build_opener", return_value=opener):
            decoded = list(client.iter_reply("hello"))

        self.assertEqual(decoded[0:2], ["你好，", "我是智能助手。"])
        self.assertEqual(decoded[4], "今天北京天气晴朗，温度25℃。")
        self.assertIsInstance(decoded[2], AgentProgress)
        self.assertEqual((decoded[2].event, decoded[2].content), ("plugin_start", "正在查询天气..."))
        self.assertEqual((decoded[3].event, decoded[3].content), ("plugin_end", "工具执行完成"))
        self.assertIsInstance(decoded[-1], AgentReply)
        self.assertEqual(decoded[-1].text, "你好，我是智能助手。今天北京天气晴朗，温度25℃。")
        headers = {key.lower(): value for key, value in opener.request.header_items()}
        self.assertIn("text/event-stream", headers["accept"])

    def test_workflow_sse_reads_nested_text_and_ignores_empty_end_node(self):
        client = AgentClient(
            "https://agentarts.example.invalid/chat",
            request_template={"query": "{message}"},
        )
        events = [
            {"event": "message", "data": {"text": "会议室状态："}},
            {"event": "message", "data": {"text": None, "node_type": "End"}},
            {
                "event": "workflow_finished",
                "data": {
                    "status": {"code": 1, "desc": "succeeded"},
                    "outputs": {"responseContent": "会议室状态：空闲"},
                },
            },
            {"event": "end"},
        ]
        body = b"".join(
            ("data: " + json.dumps(event, ensure_ascii=False) + "\n\n").encode("utf-8")
            for event in events
        )
        opener = FakeOpener(FakeResponse(body, "text/event-stream"))

        with patch("agent_client.build_opener", return_value=opener):
            decoded = list(client.iter_reply("查询A12会议室在9:00到10:00的状态"))

        self.assertEqual(decoded[0], "会议室状态：")
        self.assertIsInstance(decoded[-1], AgentReply)
        self.assertEqual(decoded[-1].text, "会议室状态：空闲")

    def test_send_message_returns_sse_summary_for_synchronous_callers(self):
        client = AgentClient(
            "https://agentarts.example.invalid/chat",
            request_template={"message": "{message}"},
        )
        body = (
            'data: {"event":"message","content":"分段","role":"assistant"}\n\n'
            'data: {"event":"summary_response","content":"完整回复","role":"assistant"}\n\n'
            'data: {"event":"end"}\n\n'
        ).encode("utf-8")
        with patch(
            "agent_client.build_opener",
            return_value=FakeOpener(FakeResponse(body, "text/event-stream")),
        ):
            reply = client.send_message("hello")
        self.assertEqual(reply.text, "完整回复")

    def test_sse_requires_end_and_surfaces_error_events_safely(self):
        client = AgentClient(
            "https://agentarts.example.invalid/chat",
            request_template={"message": "{message}"},
        )
        cases = [
            (
                'data: {"event":"summary_response","content":"已完成"}\n\n'.encode("utf-8"),
                "未收到 end",
            ),
            (
                b'data: {"event":"error","message":"Authorization: Bearer secret-token"}\n\n',
                "流式请求失败",
            ),
        ]
        for body, expected in cases:
            with self.subTest(expected=expected):
                with patch(
                    "agent_client.build_opener",
                    return_value=FakeOpener(FakeResponse(body, "text/event-stream")),
                ):
                    with self.assertRaises(AgentNetworkError) as raised:
                        list(client.iter_reply("hello"))
                self.assertIn(expected, str(raised.exception))
                self.assertNotIn("secret-token", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
