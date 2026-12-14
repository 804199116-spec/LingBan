import json
import os
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QDialog, QMessageBox

from agent_client import AgentClient, AgentConfigurationError, AgentNetworkError, AgentReply, AgentTimeoutError
from main import MessageBubble, PetWindow, PlanCardMessage, UserProfileDialog


class Endpoint(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        server = self.server
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        server.calls.append((self.path, request, dict(self.headers)))
        server.release.wait(3)
        self.send_response(server.status)
        content_type = getattr(server, "content_type", "application/json")
        self.send_header("Content-Type", content_type)
        self.end_headers()
        try:
            if content_type.split(";", 1)[0].strip() == "text/event-stream":
                for chunk in server.stream_chunks:
                    self.wfile.write(chunk)
                    self.wfile.flush()
                    if server.chunk_delay:
                        time.sleep(server.chunk_delay)
            else:
                self.wfile.write(json.dumps(server.payload).encode())
        except (BrokenPipeError, ConnectionError):
            pass


class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Endpoint)
        self.server.release = threading.Event()
        self.server.release.set()
        self.server.status = 200
        self.server.payload = {"answer": "已收到"}
        self.server.content_type = "application/json"
        self.server.stream_chunks = []
        self.server.chunk_delay = 0
        self.server.calls = []
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.release.set)
        profile = tempfile.TemporaryDirectory()
        self.addCleanup(profile.cleanup)
        env = {k: v for k, v in os.environ.items() if not k.startswith("AGENTARTS_")}
        self.url = f"http://127.0.0.1:{self.server.server_port}/mock-agent"
        env.update(LOCALAPPDATA=profile.name, AGENTARTS_API_URL=self.url,
                   AGENTARTS_REQUEST_TEMPLATE_JSON='{"input":"{message}","uid":"{user_id}"}',
                   AGENTARTS_USER_ID="fixture-user", AGENTARTS_RESPONSE_PATH="answer",
                   AGENTARTS_SNAPSHOT_PATH="state", AGENTARTS_API_KEY="fixture-only",
                   AGENTARTS_AUTH_HEADER="X-API-Key", AGENTARTS_AUTH_SCHEME="",
                   NO_PROXY="127.0.0.1", no_proxy="127.0.0.1")
        env_patch = patch.dict(os.environ, env, clear=True)
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def wait_for(self, predicate):
        deadline = time.monotonic() + 4
        while not predicate() and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertTrue(predicate())

    def test_send_by_enter_close_reopen_and_refresh_both_views(self):
        row = dict(task_id="remote7", title="实验报告", priority="P1",
                   status="pending", user_id="fixture-user")
        self.server.payload["state"] = dict(ok=True, status="all", count=1, tasks=[row])
        self.server.release.clear()
        pet = PetWindow()
        pet.open_chat()
        chat = pet.chat_window
        self.addCleanup(pet.close)
        self.addCleanup(chat.close)
        chat.open_task_panel()
        chat.task_panel.close()
        self.assertFalse(chat.user_profile_button.autoDefault())
        self.assertFalse(chat.user_profile_button.isDefault())
        chat.input_edit.setText("我有哪些任务？")
        QTest.keyClick(chat.input_edit, Qt.Key.Key_Return)
        self.assertFalse(chat.send_btn.isEnabled())
        chat.send_btn.click()
        chat.send_message()
        chat.close()
        pet.open_chat()
        self.assertIs(chat, pet.chat_window)
        self.server.release.set()
        self.wait_for(lambda: chat._agent_thread is None)
        self.assertEqual(len(self.server.calls), 1)
        _, sent, headers = self.server.calls[0]
        self.assertEqual(sent, {
            "input": "我有哪些任务？", "uid": "fixture-user"
        })
        self.assertEqual({k.lower(): v for k, v in headers.items()}["x-api-key"], "fixture-only")
        self.assertNotIn("Authorization", headers)
        self.assertTrue(chat.send_btn.isEnabled())
        self.assertEqual(chat.task_panel.table.item(0, 1).text(), "实验报告")
        self.assertIn("实验报告", chat.task_list.item(0).text())
        chat.task_list.setCurrentRow(0)
        selected_task_id = chat.task_list.currentItem().data(Qt.ItemDataRole.UserRole)
        item_count = chat.task_list.count()
        chat.refresh_task_overview()
        self.assertEqual(chat.task_list.count(), item_count)
        self.assertEqual(chat.task_list.currentItem().data(Qt.ItemDataRole.UserRole), selected_task_id)
        self.assertEqual(chat.quick_done.text(), "完成选中任务")
        self.assertIn("已收到", [b.text for b in chat.findChildren(MessageBubble)])
        for i in range(30):
            chat.add_message("user", f"消息 {i}")
        bar = chat.scroll_area.verticalScrollBar()
        self.wait_for(lambda: bar.maximum() > 0 and bar.value() == bar.maximum())
        self.server.payload = {"answer": "纯文本回复"}
        chat.input_edit.setText("你好")
        chat.send_btn.click()
        self.wait_for(lambda: chat._agent_thread is None)
        self.assertEqual(len(chat.task_panel.get_tasks()), 1)
        self.server.status = 403
        chat.input_edit.setText("试一次失败请求")
        chat.send_btn.click()
        self.wait_for(lambda: chat._agent_thread is None)
        self.assertTrue(any("403" in b.text for b in chat.findChildren(MessageBubble)))
        self.assertTrue(chat.send_btn.isEnabled())
        self.assertIn("失败", chat.status_label.text())
        chat.close()
        pet.open_chat()

    def test_remote_sync_button_sends_complete_snapshot_request(self):
        pet = PetWindow()
        chat = pet.chat_window
        self.addCleanup(pet.close)
        self.addCleanup(chat.close)

        self.assertTrue(chat.quick_sync.isEnabled())
        with patch.object(chat, "send_message") as send:
            chat.quick_sync.click()

        send.assert_called_once_with()
        self.assertEqual(chat._agent_command_display_text, "同步云端任务")
        self.assertIn("get_tasks", chat.input_edit.text())
        self.assertIn("status='all'", chat.input_edit.text())
        self.assertIn("完整 task_result JSON", chat.input_edit.text())

    def test_user_profile_dialog_collects_only_explicit_fields(self):
        dialog = UserProfileDialog("student_001")
        dialog.segment_edit.setCurrentText("学生")
        dialog.role_edit.setText("计算机专业学生")
        dialog.knowledge_edit.setText("C++ 初学者")
        dialog.interests_edit.setText("编程，桌宠、音乐")
        dialog.preferences_edit.setText("先讲思路，再给代码框架")
        values = dialog.values()
        self.assertEqual(values["user_id"], "student_001")
        self.assertEqual(values["profile"], {
            "user_segment": "学生",
            "role": "计算机专业学生",
            "knowledge_level": "C++ 初学者",
            "interaction_preferences": "先讲思路，再给代码框架",
            "interests": ["编程", "桌宠", "音乐"],
        })
        self.assertEqual(dialog.action, "save")
        dialog.close()

    def test_profile_dialog_exposes_read_action(self):
        dialog = UserProfileDialog("student_001")
        dialog.read_button.click()
        self.assertEqual(dialog.action, "read")
        self.assertEqual(dialog.values()["user_id"], "student_001")
        dialog.close()

    def test_profile_dialog_local_preview_is_explicit_and_prefills_profile(self):
        profile = {
            "user_segment": "学生",
            "role": "计算机专业学生",
            "knowledge_level": "C++ 初学者",
            "interests": ["编程", "人工智能"],
            "interaction_preferences": "先讲思路，再给代码框架",
        }
        dialog = UserProfileDialog(
            "student_001", profile=profile, local_preview=True
        )
        self.assertIn("本地预览", dialog.windowTitle())
        self.assertEqual(dialog.segment_edit.currentText(), "学生")
        self.assertEqual(dialog.role_edit.text(), "计算机专业学生")
        self.assertEqual(dialog.knowledge_edit.text(), "C++ 初学者")
        self.assertEqual(dialog.interests_edit.text(), "编程，人工智能")
        self.assertEqual(
            dialog.preferences_edit.text(), "先讲思路，再给代码框架"
        )
        self.assertEqual(dialog.read_button.text(), "查看本地画像")
        self.assertEqual(dialog.findChildren(QLabel)[0].text().find("本地预览") >= 0, True)
        dialog.close()

    def test_local_profile_button_works_without_agentarts_and_keeps_data_in_memory(self):
        clean_env = {
            key: value for key, value in os.environ.items()
            if not key.startswith("AGENTARTS_")
        }
        with patch.dict(os.environ, clean_env, clear=True):
            pet = PetWindow()
        chat = pet.chat_window
        self.addCleanup(pet.close)
        self.addCleanup(chat.close)
        self.assertFalse(chat.agent_client.configured)
        self.assertFalse(chat.quick_sync.isEnabled())
        chat.agent_client.user_id = "preview_student_01"

        def accept_local_dialog(dialog):
            self.assertTrue(dialog.local_preview)
            dialog.user_id_edit.setText("preview_student_02")
            dialog.segment_edit.setCurrentText("学生")
            dialog.role_edit.setText("计算机专业学生")
            dialog.preferences_edit.setText("先讲思路，再给代码框架")
            return QDialog.DialogCode.Accepted

        with patch.object(
            UserProfileDialog, "exec", accept_local_dialog
        ), patch.object(QMessageBox, "information") as info, \
             patch.object(chat, "send_message") as send:
            chat.user_profile_button.click()

        self.assertEqual(chat.agent_client.user_id, "preview_student_02")
        self.assertEqual(
            chat._local_profile_preview["preview_student_02"],
            {
                "user_segment": "学生",
                "role": "计算机专业学生",
                "interaction_preferences": "先讲思路，再给代码框架",
            },
        )
        self.assertEqual(chat.user_id_label.text(), "当前用户：preview_student_02")
        info.assert_called_once()
        send.assert_not_called()
        self.assertIsNone(chat._agent_thread)

    def test_switching_user_clears_old_chat_and_task_snapshot_before_profile_update(self):
        pet = PetWindow()
        chat = pet.chat_window
        self.addCleanup(pet.close)
        self.addCleanup(chat.close)
        chat.task_panel.apply_remote_tasks([
            dict(task_id="student-task", title="学生的任务", priority="P1",
                 status="pending", user_id="fixture-user")
        ])
        chat.add_message("user", "旧用户的私密消息")
        chat.add_message("assistant", "旧用户的回答")
        old_session = chat.agent_client.session_id

        profile = {
            "user_segment": "职场人士",
            "role": "产品经理",
            "knowledge_level": "熟悉项目管理",
            "interests": ["项目管理", "效率"],
        }
        with patch.object(chat, "send_message") as send:
            self.assertTrue(chat.apply_user_profile("worker_001", profile))

        self.assertEqual(chat.agent_client.user_id, "worker_001")
        self.assertNotEqual(chat.agent_client.session_id, old_session)
        self.assertEqual(chat.user_id_label.text(), "当前用户：worker_001")
        self.assertFalse(chat.task_panel.has_snapshot)
        self.assertEqual(chat.task_panel.get_tasks(), [])
        self.assertFalse(any(
            "旧用户的私密消息" in bubble.text or "旧用户的回答" in bubble.text
            for bubble in chat.findChildren(MessageBubble)
        ))
        self.assertTrue(any("已切换到用户 worker_001" in bubble.text
                            for bubble in chat.findChildren(MessageBubble)))
        send.assert_called_once()
        prompt = chat.input_edit.text()
        self.assertIn("update_user_profile", prompt)
        self.assertIn("get_user_profile", prompt)
        payload = json.loads(prompt.split("用户明确提供的画像字段：\n", 1)[1])
        self.assertEqual(payload["user_segment"], "职场人士")
        self.assertEqual(payload["role"], "产品经理")
        self.assertEqual(payload["interests"], ["项目管理", "效率"])

    def test_switching_user_without_profile_requests_read_only_lookup(self):
        pet = PetWindow()
        chat = pet.chat_window
        self.addCleanup(pet.close)
        self.addCleanup(chat.close)
        chat.task_panel.apply_remote_tasks([
            dict(task_id="old-task", title="旧用户任务", priority="P1",
                 status="pending", user_id="fixture-user")
        ])

        with patch.object(chat, "send_message") as send:
            self.assertTrue(chat.apply_user_profile("worker_002", {}, read_only=True))

        self.assertEqual(chat.agent_client.user_id, "worker_002")
        self.assertFalse(chat.task_panel.has_snapshot)
        self.assertEqual(chat.task_panel.get_tasks(), [])
        prompt = chat.input_edit.text()
        self.assertIn("get_user_profile", prompt)
        self.assertNotIn("update_user_profile", prompt)
        self.assertIn("不要更新、创建或删除画像", prompt)
        send.assert_called_once()

    def test_sse_mood_marker_updates_both_mascots_without_showing_marker(self):
        events = [
            {"event": "message", "content": "太棒了！[[mood:ha", "role": "assistant"},
            {"event": "message", "content": "ppy]]", "role": "assistant"},
            {"event": "summary_response", "content": "太棒了！[[mood:happy]]", "role": "assistant"},
            {"event": "end"},
        ]
        self.server.content_type = "text/event-stream"
        self.server.stream_chunks = [
            ("data: " + json.dumps(event, ensure_ascii=False) + "\n\n").encode("utf-8")
            for event in events
        ]

        pet = PetWindow()
        chat = pet.chat_window
        self.addCleanup(pet.close)
        self.addCleanup(chat.close)
        chat.input_edit.setText("我完成了一个重要目标！")
        chat.send_btn.click()
        self.wait_for(lambda: chat._agent_thread is None)

        bubbles = chat.findChildren(MessageBubble)
        self.assertTrue(any(bubble.text == "太棒了！" for bubble in bubbles))
        self.assertFalse(any("[[mood:" in bubble.text for bubble in bubbles))
        self.assertEqual(chat.pet_window.emotion, "happy")
        self.assertEqual(chat.preview.emotion, "happy")
        self.assertEqual(chat.mood_label.text(), "当前心情：开心")

    def test_manual_emotion_change_does_not_add_chat_message(self):
        pet = PetWindow()
        chat = pet.chat_window
        self.addCleanup(pet.close)
        self.addCleanup(chat.close)

        before = len(chat.findChildren(MessageBubble))
        chat.change_emotion("happy")

        self.assertEqual(len(chat.findChildren(MessageBubble)), before)
        self.assertEqual(chat.mood_label.text(), "当前心情：开心")
        mock_reply, _ = chat.build_mock_reply("我有点累")
        self.assertNotIn("切换", mock_reply)

        # Verify the AgentReply mood drives both the floating pet and preview,
        # without leaving queued scroll timers for other Qt tests.
        with patch.object(chat, "scroll_to_bottom"):
            chat._handle_agent_reply(AgentReply("这次做得很好！", {}, mood="happy"))
        self.assertEqual(chat.mood_label.text(), "当前心情：开心")
        self.assertEqual(chat.pet_window.emotion, "happy")
        self.assertEqual(chat.preview.emotion, "happy")
        self.assertNotIn("[[mood:", chat.findChildren(MessageBubble)[-1].text)

    def test_sse_plan_json_is_rendered_as_card_without_raw_json_bubble(self):
        plan = {
            "message_type": "plan",
            "content": {
                "plan_type": "study",
                "title": "高数期末复习计划",
                "overview": {
                    "goal": "完成高数系统复习",
                    "start_date": "2026-12-13",
                    "end_date": "2027-01-11",
                    "daily_minutes": 180,
                    "total_minutes": 5400,
                },
                "phases": [
                    {
                        "name": "基础攻坚",
                        "start_date": "2026-12-13",
                        "end_date": "2026-12-24",
                        "goal": "掌握多元微分学",
                        "topics": ["空间解析几何"],
                    }
                ],
                "tasks": [
                    {
                        "title": "整理平面与直线方程",
                        "description": "整理常见方程并完成典型题",
                        "priority": "P1",
                        "deadline": "2026-12-18T22:00:00+08:00",
                        "estimated_minutes": 90,
                    }
                ],
                "confirmation_required": True,
            },
        }
        plan_text = json.dumps(plan, ensure_ascii=False)
        events = [
            {"event": "message", "content": plan_text[:35], "role": "assistant"},
            {"event": "message", "content": plan_text[35:], "role": "assistant"},
            {"event": "summary_response", "content": plan_text, "role": "assistant"},
            {"event": "end"},
        ]
        self.server.content_type = "text/event-stream"
        self.server.stream_chunks = [
            ("data: " + json.dumps(event, ensure_ascii=False) + "\n\n").encode("utf-8")
            for event in events
        ]

        pet = PetWindow()
        chat = pet.chat_window
        self.addCleanup(pet.close)
        self.addCleanup(chat.close)
        chat.input_edit.setText("帮我制定高数复习计划")
        chat.send_btn.click()

        self.wait_for(lambda: len(chat.findChildren(PlanCardMessage)) == 1)
        self.wait_for(lambda: chat._agent_thread is None)

        card = chat.findChildren(PlanCardMessage)[0]
        labels = [label.text() for label in card.findChildren(QLabel)]
        self.assertIn("高数期末复习计划", labels)
        self.assertTrue(any("基础攻坚" in value for value in labels))
        self.assertTrue(any("整理平面与直线方程" in value for value in labels))
        self.assertTrue(any("尚未保存到任务管理" in value for value in labels))
        self.assertFalse(any(
            "message_type" in bubble.text or '"title"' in bubble.text
            for bubble in chat.findChildren(MessageBubble)
        ))


    def test_incremental_transport_updates_one_bubble(self):
        pet = PetWindow()
        chat = pet.chat_window
        self.addCleanup(pet.close)
        self.addCleanup(chat.close)
        def fixture_events(message):
            yield "一"
            yield "二"
            yield AgentReply("一二完整", {})
        with patch.object(chat.agent_client, "iter_reply", fixture_events):
            chat.input_edit.setText("模拟分段回复")
            chat.send_btn.click()
            self.wait_for(lambda: chat._agent_thread is None)
        messages = [b.text for b in chat.findChildren(MessageBubble)]
        self.assertIn("一二完整", messages)
        self.assertNotIn("一", messages)
        self.assertNotIn("一二", messages)


    def test_sse_stream_updates_one_bubble_and_shows_plugin_progress(self):
        events = [
            {"event": "message", "content": "你好，", "role": "assistant"},
            {"event": "message", "content": "我是智能助手。", "role": "assistant"},
            {"event": "plugin_start", "content": "正在查询天气..."},
            {"event": "plugin_end", "content": ""},
            {"event": "message", "content": "今天北京天气晴朗，温度25℃。", "role": "assistant"},
            {"event": "summary_response", "content": "你好，我是智能助手。今天北京天气晴朗，温度25℃。", "role": "assistant"},
            {"event": "end"},
        ]
        self.server.content_type = "text/event-stream; charset=utf-8"
        self.server.stream_chunks = [
            ("data: " + json.dumps(event, ensure_ascii=False) + "\n\n").encode("utf-8")
            for event in events
        ]
        self.server.chunk_delay = 0.06

        pet = PetWindow()
        chat = pet.chat_window
        self.addCleanup(pet.close)
        self.addCleanup(chat.close)

        chat.input_edit.setText("北京天气怎么样？")
        chat.send_btn.click()

        self.wait_for(lambda: chat.status_label.text() == "正在查询天气...")
        self.wait_for(lambda: any(
            bubble.text == "你好，我是智能助手。"
            for bubble in chat.findChildren(MessageBubble)
        ))
        self.wait_for(lambda: chat._agent_thread is None)

        final_text = "你好，我是智能助手。今天北京天气晴朗，温度25℃。"
        bubbles = chat.findChildren(MessageBubble)
        self.assertEqual(sum(bubble.text == final_text for bubble in bubbles), 1)
        self.assertFalse(any("正在查询天气" in bubble.text for bubble in bubbles))
        self.assertEqual(chat.status_label.text(), chat.agent_client.mode_label)

        _, sent, headers = self.server.calls[0]
        self.assertEqual(sent, {
            "input": "北京天气怎么样？", "uid": "fixture-user"
        })
        normalized_headers = {key.lower(): value for key, value in headers.items()}
        self.assertIn("text/event-stream", normalized_headers["accept"])

    def test_timeout_http_error_and_config_error(self):
        client = AgentClient.from_env()
        client.timeout = 0.05
        self.server.release.clear()
        with self.assertRaises(AgentTimeoutError):
            client.send_message("超时")
        self.server.release.set()
        self.server.status = 401
        self.server.payload = {"error": "fixture-only"}
        with self.assertRaises(AgentNetworkError) as error:
            client.send_message("HTTP 错误")
        self.assertNotIn("fixture-only", str(error.exception))
        with patch.dict(os.environ, {"AGENTARTS_REQUEST_TEMPLATE_JSON": ""}):
            with self.assertRaises(AgentConfigurationError):
                AgentClient.from_env()

    def test_template_must_send_user_message(self):
        for template in ({"field": "{{message}}"}, {"{message}": "constant"}):
            client = AgentClient(self.url, request_template=template)
            with self.assertRaises(AgentConfigurationError):
                client.send_message("你好")
        self.assertEqual(self.server.calls, [])

    def test_only_explicit_complete_snapshots_replace_remote_rows(self):
        client = AgentClient.from_env()
        msg = {"answer": "返回"}
        def normalize(snapshot):
            return client._normalize_response(json.dumps(dict(msg, state=snapshot)))
        empty = dict(ok=True, status="all", tasks=[], count=0)
        self.assertEqual(normalize(empty).tasks, [])
        row = dict(task_id="A", title="A", user_id="other-user", status="pending", priority="P1")
        for snapshot in (dict(empty, status="pending"), dict(empty, count=1),
                         dict(empty, has_more=True), dict(empty, count=1, tasks=[row])):
            with self.subTest(snapshot=snapshot):
                reply = normalize(snapshot)
                self.assertIsNone(reply.tasks)
                self.assertTrue(reply.snapshot_warning)
        with self.assertRaises(AgentNetworkError):
            client._normalize_response('{"id":"not-a-reply"}')
