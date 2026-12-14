"""HTTP transport for the AgentArts contract supplied by the deployment owner."""
from __future__ import annotations

import json
import logging
import math
import os
import re
import socket
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from string import Formatter
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


logger = logging.getLogger(__name__)
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_MOOD_VALUES = ("calm", "normal", "happy", "excited")
_MOOD_MARKERS = tuple(f"[[mood:{value}]]" for value in _MOOD_VALUES)
_MOOD_MARKER_RE = re.compile(r"\[\[mood:(calm|normal|happy|excited)\]\]", re.IGNORECASE)


def normalize_mood(value):
    """Return a supported mascot mood, or None for unknown/untrusted values."""
    if isinstance(value, str):
        candidate = value.strip().lower()
        if candidate in _MOOD_VALUES:
            return candidate
    return None


def split_mood(text, fallback=None):
    """Remove all mood markers from display text and choose JSON mood or last marker."""
    source = text if isinstance(text, str) else ""
    matches = list(_MOOD_MARKER_RE.finditer(source))
    marker_mood = matches[-1].group(1).lower() if matches else None
    mood = normalize_mood(fallback) or marker_mood or "normal"
    clean = _MOOD_MARKER_RE.sub("", source).strip()
    return clean, mood


def split_stream_mood_fragment(text):
    """Hide any trailing prefix of a mood marker, including split opening brackets."""
    source = text if isinstance(text, str) else ""
    lowered = source.lower()
    pending_length = 0
    for marker in _MOOD_MARKERS:
        max_length = min(len(lowered), len(marker) - 1)
        for length in range(max_length, 0, -1):
            if lowered.endswith(marker[:length]):
                pending_length = max(pending_length, length)
                break
    pending = source[-pending_length:] if pending_length else ""
    if pending:
        source = source[:-pending_length]
    clean, _ = split_mood(source)
    return clean, pending


class AgentClientError(RuntimeError):
    """A user-facing error that can safely be shown in the desktop UI."""


class AgentConfigurationError(AgentClientError):
    pass


class AgentNetworkError(AgentClientError):
    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class AgentTimeoutError(AgentNetworkError):
    pass


class AgentAuthenticationError(AgentNetworkError):
    """The service rejected the credentials with HTTP 401."""


class AgentPermissionError(AgentNetworkError):
    """The service denied access with HTTP 403."""


class AgentNotFoundError(AgentNetworkError):
    """The configured resource was not found with HTTP 404."""


class AgentRateLimitError(AgentNetworkError):
    """The service rate limited the request with HTTP 429."""


class AgentServerError(AgentNetworkError):
    """The service returned a server-side HTTP 5xx error."""


def _safe_error_summary(value: Any) -> str:
    """Keep diagnostics short and remove credential-like values."""
    summary = str(value or "").replace("\r", " ").replace("\n", " ").strip()
    summary = re.sub(r"(?i)bearer\s+[^\s,;]+", "Bearer <redacted>", summary)
    summary = re.sub(
        r"(?i)(authorization|proxy-authorization|x-api-key|cookie|set-cookie)\s*[:=]\s*[^\r\n]+",
        r"\1=<redacted>",
        summary,
    )
    return summary[:160]


@dataclass(frozen=True)
class AgentReply:
    text: str
    raw: Any
    tasks: list[dict] | None = None
    snapshot_warning: str = ""
    plan: dict | None = None
    mood: str = "normal"


@dataclass(frozen=True)
class AgentProgress:
    """A non-chat event used to update the UI status while a tool is running."""

    event: str
    content: str = ""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # Credentials are scoped to the configured endpoint.


def field(data, path):
    """Resolve an explicitly configured dotted path (indices address arrays)."""
    for key in path.split(".") if path else ():
        if isinstance(data, dict) and key in data:
            data = data[key]
        elif isinstance(data, list) and key.isascii() and key.isdecimal() and int(key) < len(data):
            data = data[int(key)]
        else:
            return None
    return data


def parse_plan_message(text):
    """Return a validated plan payload and preserve an optional mascot mood."""
    if not isinstance(text, str):
        return None

    marker_matches = list(_MOOD_MARKER_RE.finditer(text))
    marker_mood = marker_matches[-1].group(1).lower() if marker_matches else None
    display_source = _MOOD_MARKER_RE.sub("", text)
    candidate = display_source.strip().lstrip("\ufeff")
    fence = chr(96) * 3
    if candidate.startswith(fence):
        lines = candidate.splitlines()
        if (len(lines) >= 3 and lines[-1].strip() == fence
                and lines[0].strip().lower() in (fence, fence + "json")):
            candidate = "\n".join(lines[1:-1]).strip()

    try:
        payload = json.loads(candidate)
    except (TypeError, ValueError):
        return None

    if not isinstance(payload, dict):
        return None
    wrapper_mood = normalize_mood(payload.get("mood")) or marker_mood
    if payload.get("message_type") == "plan":
        payload = payload.get("content")
        if isinstance(payload, str):
            parsed = parse_plan_message(payload)
            if parsed is not None and wrapper_mood:
                parsed.setdefault("mood", wrapper_mood)
            return parsed
        if isinstance(payload, dict):
            payload = dict(payload)
            if wrapper_mood:
                payload.setdefault("mood", wrapper_mood)
    if not isinstance(payload, dict):
        return None

    title = payload.get("title")
    overview = payload.get("overview")
    phases = payload.get("phases")
    tasks = payload.get("tasks")
    if (not isinstance(title, str) or not title.strip()
            or not isinstance(overview, dict)
            or not isinstance(phases, list)
            or not isinstance(tasks, list)
            or not all(isinstance(item, dict) for item in phases + tasks)):
        return None
    if "confirmation_required" in payload and not isinstance(payload["confirmation_required"], bool):
        return None
    if wrapper_mood:
        payload.setdefault("mood", wrapper_mood)
    return dict(payload)

def complete_snapshot(data, user_id):
    """Accept a complete get_tasks(all) snapshot in legacy or phase-two format."""
    if not isinstance(data, dict):
        return None

    # Phase-two MCP tools use {success, data, message, error_code}.
    # Keep compatibility with the earlier desktop contract {ok, status, ...}.
    if data.get("success") is True:
        if data.get("error_code") not in (None, ""):
            return None
        data = data.get("data")
    elif data.get("ok") is not True:
        return None

    if not isinstance(data, dict) or data.get("status") != "all":
        return None
    tasks = data.get("tasks")
    if (not isinstance(tasks, list) or type(data.get("count")) is not int
            or data["count"] != len(tasks) or data.get("has_more") or data.get("next_cursor")):
        return None

    ids = set()
    owners = set()
    for row in tasks:
        if not isinstance(row, dict):
            return None
        if not all(isinstance(row.get(key), str) and row[key].strip()
                   for key in ("task_id", "title", "user_id")):
            return None
        tid = row["task_id"]
        if (tid in ids or row.get("status") not in ("pending", "completed")
                or row.get("priority") not in ("P0", "P1", "P2")
                or not isinstance(row.get("deadline"), (str, type(None)))
                or not isinstance(row.get("estimated_minutes"), (int, type(None)))
                or not isinstance(row.get("description", ""), str)):
            return None
        ids.add(tid)
        owners.add(row["user_id"])
    if len(owners) > 1 or (owners and user_id and owners != {user_id}):
        return None
    return [dict(row) for row in tasks]


def parse_task_result_message(text, user_id=None, fallback_mood=None):
    """Extract assistant text and a full task snapshot from the task-result protocol."""
    if not isinstance(text, str):
        return None

    candidate = text.strip().lstrip("\ufeff")
    fence = chr(96) * 3
    if candidate.startswith(fence):
        lines = candidate.splitlines()
        if (len(lines) >= 3 and lines[-1].strip() == fence
                and lines[0].strip().lower() in (fence, fence + "json")):
            candidate = "\n".join(lines[1:-1]).strip()

    try:
        payload = json.loads(candidate)
    except (TypeError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None

    is_task_result = payload.get("message_type") == "task_result"
    body = payload.get("content")
    if is_task_result and isinstance(body, dict):
        merged = dict(payload)
        merged.update(body)
        payload = merged
    elif is_task_result and isinstance(body, str):
        try:
            nested = json.loads(body)
        except ValueError:
            nested = None
        if isinstance(nested, dict):
            merged = dict(payload)
            merged.update(nested)
            payload = merged
        elif not isinstance(payload.get("assistant_text"), str):
            payload["assistant_text"] = body

    if not is_task_result and "task_snapshot" not in payload:
        return None

    assistant_text = payload.get("assistant_text")
    if not isinstance(assistant_text, str) or not assistant_text.strip():
        for key in ("text", "message"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                assistant_text = value
                break
    if not isinstance(assistant_text, str) or not assistant_text.strip():
        assistant_text = "任务结果已返回。"

    assistant_text, mood = split_mood(
        assistant_text,
        normalize_mood(payload.get("mood")) or normalize_mood(fallback_mood),
    )

    snapshot = payload.get("task_snapshot")
    if isinstance(snapshot, str):
        try:
            snapshot = json.loads(snapshot)
        except ValueError:
            snapshot = None
    tasks = complete_snapshot(snapshot, user_id) if snapshot is not None else None
    warning = (
        "未收到有效的完整任务清单，保留上一次显示。"
        if tasks is None else ""
    )
    return {
        "text": assistant_text,
        "tasks": tasks,
        "snapshot_warning": warning,
        "mood": mood,
    }


class AgentClient:
    """Blocking HTTP adapter for the AgentArts SSE stream and legacy responses.

    SSE message events are yielded as text fragments, plugin events as progress
    notifications, and summary_response is returned only after the end event.
    """

    def __init__(
        self, endpoint: str | None, *, agent_id=None, api_key=None, user_id=None,
        timeout=30.0, request_template=None, response_path=None, snapshot_path=None,
        auth_header="Authorization", auth_scheme=None, session_id=None,
    ):
        self.endpoint = (endpoint or "").strip()
        self.agent_id = agent_id or ""
        self.user_id = user_id or ""
        self.api_key = api_key or ""
        self.session_id = session_id or str(uuid.uuid4())
        self.timeout = timeout
        self.request_template = request_template
        self.response_path = (response_path or "").strip()
        self.snapshot_path = (snapshot_path or "").strip()
        self.auth_header = auth_header
        if auth_scheme is None:
            auth_scheme = "Bearer" if auth_header.lower() == "authorization" else ""
        self.auth_scheme = auth_scheme

    @classmethod
    def from_env(cls):
        endpoint = os.getenv("AGENTARTS_API_URL", "").strip()
        raw = os.getenv("AGENTARTS_REQUEST_TEMPLATE_JSON", "").strip()
        settings = {k: v for k, v in os.environ.items() if k.startswith("AGENTARTS_") and v.strip()}
        if not endpoint and not raw and not (settings.keys() - {"AGENTARTS_TIMEOUT_SECONDS", "AGENTARTS_AUTH_HEADER", "AGENTARTS_AUTH_SCHEME"}):
            return cls(None)
        if not endpoint or not raw:
            raise AgentConfigurationError("请同时配置 AgentArts 地址和请求模板")
        try:
            template = json.loads(raw)
            timeout = float(os.getenv("AGENTARTS_TIMEOUT_SECONDS", "30"))
        except (TypeError, ValueError) as exc:
            raise AgentConfigurationError("请检查请求模板 JSON 和超时秒数") from exc
        if not isinstance(template, dict) or not math.isfinite(timeout) or timeout <= 0:
            raise AgentConfigurationError("请求模板应为 JSON 对象，超时应为有限正数")
        return cls(endpoint, agent_id=os.getenv("AGENTARTS_AGENT_ID"),
                   user_id=os.getenv("AGENTARTS_USER_ID"), timeout=timeout,
                   api_key=os.getenv("AGENTARTS_API_KEY") or os.getenv("AGENTARTS_TOKEN"),
                   session_id=os.getenv("AGENTARTS_SESSION_ID") or None,
                   request_template=template, response_path=os.getenv("AGENTARTS_RESPONSE_PATH"),
                   snapshot_path=os.getenv("AGENTARTS_SNAPSHOT_PATH"),
                   auth_header=os.getenv("AGENTARTS_AUTH_HEADER") or "Authorization",
                   auth_scheme=os.getenv("AGENTARTS_AUTH_SCHEME"))

    @property
    def configured(self):
        return bool(self.endpoint and self.request_template is not None)

    @property
    def mode_label(self):
        return "AgentArts 已配置" if self.configured else "本地演示 · 待配置 AgentArts"

    def switch_user(self, user_id: str) -> bool:
        """Switch the active profile namespace and start a fresh AgentArts session."""
        candidate = user_id.strip() if isinstance(user_id, str) else ""
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", candidate):
            raise AgentConfigurationError(
                "用户 ID 只能包含英文、数字、连字符和下划线，长度不超过 128"
            )
        if candidate == self.user_id:
            return False
        self.user_id = candidate
        self.session_id = str(uuid.uuid4())
        return True

    def _render(self, value, message, user_id, used_fields=None):
        context = {"message": message, "agent_id": self.agent_id, "user_id": user_id or self.user_id}
        if isinstance(value, dict):
            return {k: self._render(v, message, user_id, used_fields) for k, v in value.items()}
        if isinstance(value, list):
            return [self._render(v, message, user_id, used_fields) for v in value]
        if isinstance(value, str):
            try:
                for _, name, spec, conv in Formatter().parse(value):
                    if used_fields is not None and name is not None:
                        used_fields.add(name)
                    if name is not None and (name not in context or not context[name] or spec or conv):
                        raise AgentConfigurationError("模板变量未知、缺少取值或包含不支持的格式")
                return value.format(**context)
            except ValueError as exc:
                raise AgentConfigurationError("请求模板的占位符格式有误") from exc
        return value

    def _build_request(self, message, user_id=None):
        if not self.configured:
            raise AgentConfigurationError("缺少 AgentArts 地址或请求模板")
        try:
            url = urlsplit(self.endpoint)
            if not url.hostname or url.username or url.password or url.scheme not in ("http", "https"):
                raise ValueError()
            if url.scheme == "http" and url.hostname not in ("127.0.0.1", "localhost", "::1"):
                raise ValueError()
        except ValueError as exc:
            raise AgentConfigurationError("请提供 HTTPS 服务地址或本机 HTTP 测试地址") from exc

        used_fields = set()
        payload = self._render(self.request_template, message, user_id, used_fields)
        if "message" not in used_fields:
            raise AgentConfigurationError("请求模板缺少 {message}，无法发送用户输入")

        effective_user_id = user_id or self.user_id
        if effective_user_id:
            if not isinstance(payload, dict):
                raise AgentConfigurationError("多用户模式要求请求模板生成 JSON 对象")
            # Bind the stable identity to the AgentArts workflow input as well as the gateway header.
            payload = dict(payload)
            payload["user_id"] = effective_user_id
        if not isinstance(self.session_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", self.session_id):
            raise AgentConfigurationError("会话 ID 只能包含英文、数字、连字符和下划线，长度不超过 64")
        if effective_user_id and (
            not isinstance(effective_user_id, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", effective_user_id)
        ):
            raise AgentConfigurationError("用户 ID 只能包含英文、数字、连字符和下划线，长度不超过 128")

        headers = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream, application/json, text/plain",
            "X-Hw-Agentarts-Session-Id": self.session_id,
        }
        if effective_user_id:
            headers["X-Hw-Agentgateway-User-Id"] = effective_user_id
        if self.api_key:
            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9-]*", self.auth_header):
                raise AgentConfigurationError("鉴权头名称格式无效")
            headers[self.auth_header] = " ".join(s for s in (self.auth_scheme, self.api_key) if s)

        request = Request(
            self.endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            method="POST",
            headers=headers,
        )
        handlers = [_NoRedirect()]
        if url.hostname in ("127.0.0.1", "localhost", "::1"):
            handlers.append(ProxyHandler({}))
        return request, handlers

    def iter_reply(self, message, *, user_id=None) -> Iterator[str | AgentProgress | AgentReply]:
        """Yield message deltas and tool progress, then one final AgentReply."""
        request, handlers = self._build_request(message, user_id)
        try:
            with build_opener(*handlers).open(request, timeout=self.timeout) as response:
                mime = response.headers.get_content_type()
                if mime == "text/event-stream":
                    yield from self._iter_sse_reply(response, user_id=user_id)
                    return
                if mime not in ("application/json", "text/plain") and not mime.endswith("+json"):
                    raise AgentNetworkError("服务返回了不支持的内容类型，请核对部署协议")
                raw = response.read(_MAX_RESPONSE_BYTES + 1)
                if len(raw) > _MAX_RESPONSE_BYTES:
                    raise AgentNetworkError("AgentArts 响应超过桌面端的 2 MiB 上限")
                body = raw.decode("utf-8")
                yield self._normalize_response(body, user_id=user_id, plain=mime == "text/plain")
        except HTTPError as exc:
            error_type: type[AgentNetworkError]
            if exc.code == 401:
                error_type = AgentAuthenticationError
            elif exc.code == 403:
                error_type = AgentPermissionError
            elif exc.code == 404:
                error_type = AgentNotFoundError
            elif exc.code == 429:
                error_type = AgentRateLimitError
            elif 500 <= exc.code <= 599:
                error_type = AgentServerError
            else:
                error_type = AgentNetworkError
            summary = _safe_error_summary(exc.reason)
            exc.close()
            logger.warning(
                "AgentArts HTTP error status=%s summary=%s",
                exc.code,
                summary or "no diagnostic detail",
            )
            detail = f"：{summary}" if summary else ""
            raise error_type(
                f"AgentArts 返回 HTTP {exc.code}{detail}",
                status_code=exc.code,
            ) from None
        except (socket.timeout, TimeoutError):
            raise AgentTimeoutError("AgentArts 请求超时，请检查任务状态后再重试") from None
        except URLError as exc:
            if isinstance(exc.reason, (TimeoutError, socket.timeout)):
                raise AgentTimeoutError("AgentArts 请求超时，请检查任务状态后再重试") from None
            raise AgentNetworkError("无法连接 AgentArts，请检查网络、证书及服务地址") from None
        except ValueError:
            raise AgentNetworkError("AgentArts 地址、请求头或响应编码格式有误") from None
        except OSError:
            raise AgentNetworkError("AgentArts 网络连接中断，请稍后检查任务状态") from None

    def send_message(self, message, *, user_id=None):
        """Synchronous compatibility wrapper; for SSE it returns summary_response."""
        final_reply = None
        for event in self.iter_reply(message, user_id=user_id):
            if isinstance(event, AgentReply):
                final_reply = event
        if final_reply is None:
            raise AgentNetworkError("AgentArts 响应结束，缺少最终回复")
        return final_reply

    def _iter_sse_reply(self, response, *, user_id=None):
        """Decode SSE frames whose JSON data contains an AgentArts event name."""
        total_bytes = 0
        data_lines = []
        fallback_event = None
        summary_reply = None
        ended = False

        def dispatch(frame_data, event_name):
            nonlocal summary_reply, ended
            try:
                payload = json.loads(frame_data)
            except ValueError:
                raise AgentNetworkError("AgentArts 流式事件不是有效 JSON") from None
            if not isinstance(payload, dict):
                raise AgentNetworkError("AgentArts 流式事件格式无效")

            event = payload.get("event") or event_name
            if not isinstance(event, str):
                return None

            if event == "message":
                role = payload.get("role")
                if role not in (None, "assistant"):
                    return None

                # Agent mode emits top-level content; workflow and multi-agent
                # modes emit data.text. End-node messages may legitimately have
                # text=null and should not abort an otherwise successful stream.
                content = payload.get("content")
                if content is None and isinstance(payload.get("data"), dict):
                    nested = payload["data"]
                    content = nested.get("text")
                    if content is None:
                        content = nested.get("summary")
                if content is None:
                    return None
                if not isinstance(content, str):
                    raise AgentNetworkError("AgentArts message 文本字段格式无效")
                return ("delta", content)

            if event in ("plugin_start", "plugin_end"):
                content = payload.get("content", "")
                if not isinstance(content, str):
                    content = ""
                if not content:
                    plugin = payload.get("plugin")
                    name = plugin.get("name") if isinstance(plugin, dict) else None
                    if event == "plugin_start":
                        content = f"正在调用工具：{name}" if isinstance(name, str) and name else "正在调用工具…"
                    else:
                        content = "工具执行完成"
                return ("progress", AgentProgress(event, content))

            if event == "summary_response":
                content = payload.get("content")
                if content is None and isinstance(payload.get("data"), dict):
                    content = payload["data"].get("content")
                if isinstance(content, dict):
                    content = json.dumps(content, ensure_ascii=False)
                if not isinstance(content, str) or not content.strip():
                    raise AgentNetworkError("AgentArts summary_response 缺少最终回复文本")
                event_mood = payload.get("mood")
                if not event_mood and isinstance(payload.get("data"), dict):
                    event_mood = payload["data"].get("mood")
                task_result = parse_task_result_message(
                    content.strip(), user_id or self.user_id, fallback_mood=event_mood
                )
                if task_result is not None:
                    summary_reply = AgentReply(
                        task_result["text"],
                        payload,
                        tasks=task_result["tasks"],
                        snapshot_warning=task_result["snapshot_warning"],
                        mood=task_result["mood"],
                    )
                else:
                    plan = parse_plan_message(content.strip())
                    if plan is not None:
                        display_text = "已生成计划，请查看下方计划卡片。"
                        mood = normalize_mood(plan.get("mood")) or normalize_mood(event_mood) or "normal"
                    else:
                        display_text, mood = split_mood(content.strip(), event_mood)
                    summary_reply = AgentReply(display_text, payload, plan=plan, mood=mood)
                return None

            if event == "workflow_finished":
                data = payload.get("data")
                if isinstance(data, dict):
                    status = data.get("status")
                    if isinstance(status, dict) and (
                        status.get("code") == 2 or status.get("desc") == "failed"
                    ):
                        detail = data.get("error_message") or data.get("error_msg") or "工作流执行失败"
                        raise AgentNetworkError(f"AgentArts 工作流执行失败：{_safe_error_summary(detail)}")
                    outputs = data.get("outputs")
                    content = outputs.get("responseContent") if isinstance(outputs, dict) else None
                    event_mood = (
                        outputs.get("mood") if isinstance(outputs, dict) else None
                    ) or data.get("mood") or payload.get("mood")
                    if isinstance(content, dict):
                        content = json.dumps(content, ensure_ascii=False)
                    if isinstance(content, str) and content.strip():
                        task_result = parse_task_result_message(
                            content.strip(), user_id or self.user_id, fallback_mood=event_mood
                        )
                        if task_result is not None:
                            summary_reply = AgentReply(
                                task_result["text"],
                                payload,
                                tasks=task_result["tasks"],
                                snapshot_warning=task_result["snapshot_warning"],
                                mood=task_result["mood"],
                            )
                        else:
                            plan = parse_plan_message(content.strip())
                            if plan is not None:
                                display_text = "已生成计划，请查看下方计划卡片。"
                                mood = normalize_mood(plan.get("mood")) or normalize_mood(event_mood) or "normal"
                            else:
                                display_text, mood = split_mood(content.strip(), event_mood)
                            summary_reply = AgentReply(display_text, payload, plan=plan, mood=mood)
                return None

            if event in ("end", "done"):
                ended = True
                return None

            if event in ("error", "chat.error", "exception"):
                detail = payload.get("message") or payload.get("error") or payload.get("content")
                if isinstance(detail, dict):
                    detail = detail.get("message") or detail.get("detail")
                if not detail and isinstance(payload.get("data"), dict):
                    data = payload["data"]
                    detail = data.get("message") or data.get("error_msg") or data.get("error_reason")
                safe_detail = _safe_error_summary(detail)
                suffix = f"：{safe_detail}" if safe_detail else ""
                raise AgentNetworkError(f"AgentArts 流式请求失败{suffix}")

            # Ignore future event types that do not affect the chat transcript.
            return None

        while True:
            raw_line = response.readline(_MAX_RESPONSE_BYTES + 1)
            if not raw_line:
                break
            total_bytes += len(raw_line)
            if total_bytes > _MAX_RESPONSE_BYTES:
                raise AgentNetworkError("AgentArts 流式响应超过桌面端的 2 MiB 上限")
            try:
                line = raw_line.decode("utf-8")
            except UnicodeDecodeError:
                raise AgentNetworkError("AgentArts 流式响应不是有效 UTF-8 文本") from None

            if line.endswith("\n"):
                line = line[:-1]
            if line.endswith("\r"):
                line = line[:-1]
            if not data_lines and total_bytes == len(raw_line):
                line = line.lstrip("\ufeff")

            if line == "":
                if data_lines:
                    result = dispatch("\n".join(data_lines), fallback_event)
                    data_lines = []
                    if result:
                        kind, value = result
                        if kind == "delta" and value:
                            yield value
                        elif kind == "progress":
                            yield value
                fallback_event = None
                if ended:
                    break
                continue

            if line.startswith(":"):
                continue
            field_name, separator, field_value = line.partition(":")
            if separator and field_value.startswith(" "):
                field_value = field_value[1:]
            if field_name == "data":
                data_lines.append(field_value)
            elif field_name == "event":
                fallback_event = field_value

        # A final frame may be sent without the optional trailing blank line.
        if data_lines and not ended:
            result = dispatch("\n".join(data_lines), fallback_event)
            if result:
                kind, value = result
                if kind == "delta" and value:
                    yield value
                elif kind == "progress":
                    yield value

        if not ended:
            raise AgentNetworkError("AgentArts 流式响应提前结束，未收到 end 事件")
        if summary_reply is None:
            raise AgentNetworkError("AgentArts 流式响应已结束，但没有 summary_response 或 workflow_finished 最终结果")
        yield summary_reply

    def _normalize_response(self, text, *, user_id=None, plain=False):
        effective_user_id = user_id or self.user_id
        if plain and not self.response_path and text.strip():
            task_result = parse_task_result_message(text.strip(), effective_user_id)
            if task_result is not None:
                return AgentReply(
                    task_result["text"],
                    text,
                    tasks=task_result["tasks"],
                    snapshot_warning=task_result["snapshot_warning"],
                    mood=task_result["mood"],
                )
            plan = parse_plan_message(text.strip())
            if plan is not None:
                display_text = "已生成计划，请查看下方计划卡片。"
                mood = normalize_mood(plan.get("mood")) or "normal"
            else:
                display_text, mood = split_mood(text.strip())
            return AgentReply(display_text, text, plan=plan, mood=mood)
        try:
            data = json.loads(text)
        except ValueError:
            raise AgentNetworkError("AgentArts 响应为空或不是配置所需的 JSON") from None

        if (not self.response_path and isinstance(data, dict)
                and (data.get("message_type") == "task_result"
                     or ("assistant_text" in data and "task_snapshot" in data))):
            msg = json.dumps(data, ensure_ascii=False)
        else:
            msg = field(data, self.response_path)
        if isinstance(msg, dict):
            msg = json.dumps(msg, ensure_ascii=False)
        if not isinstance(msg, str) or not msg.strip():
            raise AgentNetworkError("没有找到回复文本，请核对 AGENTARTS_RESPONSE_PATH")

        obj = field(data, self.snapshot_path) if self.snapshot_path else None
        if obj is None and isinstance(data, dict):
            obj = data.get("task_snapshot")

        outer_mood = None
        if isinstance(data, dict):
            outer_mood = normalize_mood(data.get("mood"))
            if outer_mood is None:
                outer_mood = normalize_mood(field(data, "data.mood"))

        task_result = parse_task_result_message(
            msg.strip(), effective_user_id, fallback_mood=outer_mood
        )
        if task_result is not None:
            tasks = task_result["tasks"]
            warning = task_result["snapshot_warning"]
            # A separately configured full snapshot remains a valid fallback.
            if tasks is None and obj is not None:
                fallback_tasks = complete_snapshot(obj, effective_user_id)
                if fallback_tasks is not None:
                    tasks = fallback_tasks
                    warning = ""
            return AgentReply(
                task_result["text"],
                data,
                tasks=tasks,
                snapshot_warning=warning,
                mood=task_result["mood"],
            )

        tasks = complete_snapshot(obj, effective_user_id) if obj is not None else None
        warning = "未收到有效的完整任务清单，保留上一次显示。" if obj is not None and tasks is None else ""
        plan = parse_plan_message(msg.strip())
        if plan is not None:
            display_text = "已生成计划，请查看下方计划卡片。"
            mood = normalize_mood(plan.get("mood")) or outer_mood or "normal"
        else:
            display_text, mood = split_mood(msg.strip(), outer_mood)
        return AgentReply(display_text, data, tasks, warning, plan, mood)
