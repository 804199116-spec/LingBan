import json
import unittest

from agent_client import AgentClient, AgentConfigurationError, AgentNetworkError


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


if __name__ == "__main__":
    unittest.main()
