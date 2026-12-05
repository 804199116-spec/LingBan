"""Configuration-driven AgentArts HTTP client.

The AgentArts endpoint and wire format are intentionally supplied by the
environment.  This module does not guess a service URL, request schema, or
credential.  Until those values are supplied, the desktop UI remains in an
explicit demo mode.
"""

from __future__ import annotations

import json
import logging
import os
import socket
from dataclasses import dataclass
from string import Formatter
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


logger = logging.getLogger(__name__)


class AgentClientError(RuntimeError):
    """Base error raised by the AgentArts adapter."""


class AgentConfigurationError(AgentClientError):
    """Required endpoint or request template is missing."""


class AgentNetworkError(AgentClientError):
    """The endpoint could not be reached or returned an HTTP error."""


class AgentTimeoutError(AgentNetworkError):
    """The endpoint did not respond before the configured timeout."""


@dataclass(frozen=True)
class AgentReply:
    """Normalized response exposed to the UI."""

    text: str
    raw: Any


class AgentClient:
    """Small synchronous HTTP adapter, safe to call from a worker thread.

    ``request_template`` is a JSON object supplied by the integration owner.
    String values may contain ``{message}``, ``{agent_id}``, and ``{user_id}``.
    This keeps the desktop client independent from an undocumented AgentArts
    request schema.
    """

    def __init__(
        self,
        endpoint: str | None,
        *,
        agent_id: str | None = None,
        api_key: str | None = None,
        timeout: float = 30.0,
        request_template: dict[str, Any] | None = None,
        response_path: str | None = None,
    ) -> None:
        self.endpoint = (endpoint or "").strip()
        self.agent_id = (agent_id or "").strip()
        self.api_key = (api_key or "").strip()
        self.timeout = timeout
        self.request_template = request_template
        self.response_path = (response_path or "").strip()

    @classmethod
    def from_env(cls) -> "AgentClient":
        endpoint = os.getenv("AGENTARTS_API_URL", "").strip()
        template_text = os.getenv("AGENTARTS_REQUEST_TEMPLATE_JSON", "").strip()
        template = None
        if template_text:
            try:
                parsed = json.loads(template_text)
            except json.JSONDecodeError as exc:
                raise AgentConfigurationError(
                    "AGENTARTS_REQUEST_TEMPLATE_JSON 不是有效 JSON"
                ) from exc
            if not isinstance(parsed, dict):
                raise AgentConfigurationError(
                    "AGENTARTS_REQUEST_TEMPLATE_JSON 必须是 JSON 对象"
                )
            template = parsed

        timeout_text = os.getenv("AGENTARTS_TIMEOUT_SECONDS", "30")
        try:
            timeout = max(1.0, float(timeout_text))
        except ValueError as exc:
            raise AgentConfigurationError(
                "AGENTARTS_TIMEOUT_SECONDS 必须是数字"
            ) from exc

        return cls(
            endpoint,
            agent_id=os.getenv("AGENTARTS_AGENT_ID"),
            api_key=os.getenv("AGENTARTS_API_KEY") or os.getenv("AGENTARTS_TOKEN"),
            timeout=timeout,
            request_template=template,
            response_path=os.getenv("AGENTARTS_RESPONSE_PATH"),
        )

    @property
    def configured(self) -> bool:
        return bool(self.endpoint and self.request_template is not None)

    @property
    def mode_label(self) -> str:
        return "AgentArts 已配置" if self.configured else "演示模式 · 待配置 AgentArts"

    def send_message(self, message: str, *, user_id: str | None = None) -> AgentReply:
        if not self.endpoint:
            raise AgentConfigurationError("未配置 AGENTARTS_API_URL")
        if self.request_template is None:
            raise AgentConfigurationError(
                "未配置 AGENTARTS_REQUEST_TEMPLATE_JSON，无法确定 AgentArts 请求格式"
            )

        payload = self._render(self.request_template, message, user_id)
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
            headers["X-API-Key"] = self.api_key

        request = Request(self.endpoint, data=body, headers=headers, method="POST")
        try:
            with urlopen(request, timeout=self.timeout) as response:
                response_body = response.read().decode("utf-8")
        except socket.timeout as exc:
            logger.warning("AgentArts request timed out after %s seconds", self.timeout)
            raise AgentTimeoutError("AgentArts 请求超时，请稍后重试") from exc
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            logger.warning("AgentArts returned HTTP %s: %s", exc.code, detail)
            raise AgentNetworkError(
                f"AgentArts 返回 HTTP {exc.code}: {detail or exc.reason}"
            ) from exc
        except URLError as exc:
            logger.warning("AgentArts connection failed: %s", exc.reason)
            raise AgentNetworkError(f"无法连接 AgentArts：{exc.reason}") from exc
        except TimeoutError as exc:
            logger.warning("AgentArts request timed out")
            raise AgentTimeoutError("AgentArts 请求超时，请稍后重试") from exc

        return self._normalize_response(response_body)

    def _render(self, value: Any, message: str, user_id: str | None) -> Any:
        context = {
            "message": message,
            "agent_id": self.agent_id,
            "user_id": user_id or "",
        }
        if isinstance(value, dict):
            return {key: self._render(item, message, user_id) for key, item in value.items()}
        if isinstance(value, list):
            return [self._render(item, message, user_id) for item in value]
        if isinstance(value, str):
            fields = {field for _, field, _, _ in Formatter().parse(value) if field}
            unknown = fields.difference(context)
            if unknown:
                raise AgentConfigurationError(
                    f"请求模板包含未知变量：{', '.join(sorted(unknown))}"
                )
            return value.format(**context)
        return value

    def _normalize_response(self, text: str) -> AgentReply:
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            if text.strip():
                return AgentReply(text=text.strip(), raw=text)
            raise AgentNetworkError("AgentArts 返回了空响应")

        value: Any = data
        if self.response_path:
            for part in self.response_path.split("."):
                if not isinstance(value, dict) or part not in value:
                    raise AgentNetworkError(
                        f"AgentArts 响应缺少配置的字段路径：{self.response_path}"
                    )
                value = value[part]
        else:
            value = self._find_text(data)

        if isinstance(value, str) and value.strip():
            return AgentReply(text=value.strip(), raw=data)
        raise AgentNetworkError("AgentArts 响应中没有可显示的文本")

    def _find_text(self, value: Any) -> Any:
        if isinstance(value, str):
            return value
        if isinstance(value, list):
            for item in value:
                found = self._find_text(item)
                if found:
                    return found
            return None
        if isinstance(value, dict):
            for key in ("reply", "response", "message", "text", "content"):
                if key in value:
                    found = self._find_text(value[key])
                    if found:
                        return found
            for item in value.values():
                found = self._find_text(item)
                if found:
                    return found
        return None
