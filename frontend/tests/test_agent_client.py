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
    AgentNotFoundError,
    AgentPermissionError,
    AgentRateLimitError,
    AgentServerError,
    AgentTimeoutError,
)


class FakeResponse:
    def __init__(self, body=b"ok", content_type="text/plain"):
        self.body = body
        self.headers = Message()
        self.headers["Content-Type"] = content_type

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def read(self, *_args):
        return self.body


class FakeOpener:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error

    def open(self, _request, timeout):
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


if __name__ == "__main__":
    unittest.main()
