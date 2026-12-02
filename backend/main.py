"""LingBan MCP Server 入口。

- 传输协议：Streamable HTTP
- 入口路径：/mcp
- 鉴权：Authorization: Bearer <MCP_API_KEY> 或 X-API-Key: <MCP_API_KEY>

启动：
    .\\.venv\\Scripts\\python.exe main.py
或：
    .\\.venv\\Scripts\\python.exe -m uvicorn main:app --host 0.0.0.0 --port 8000
"""

import hmac

import uvicorn
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from config.settings import settings
from database.init_db import init_db
from server.mcp_server import mcp

MCP_PATH = "/mcp"


class ApiKeyMiddleware(BaseHTTPMiddleware):
    """所有 /mcp 请求都必须带正确的 API Key。

    注意：永远不要把完整密钥写进日志；这里只用 hmac.compare_digest 做常量时间比较。
    """

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        protected = path.rstrip("/") == MCP_PATH or path.startswith(MCP_PATH + "/")

        if protected:
            token = request.headers.get("x-api-key", "")
            if not token:
                authorization = request.headers.get("authorization", "")
                if authorization.lower().startswith("bearer "):
                    token = authorization[7:].strip()

            expected = settings.mcp_api_key
            # 没配置 key 时一律拒绝，避免"忘了配就是裸奔"
            if not expected or not hmac.compare_digest(token, expected):
                return JSONResponse({"error": "unauthorized"}, status_code=401)

        return await call_next(request)


# 建表是幂等的，放在模块级保证 `uvicorn main:app` 启动时也能自动初始化
init_db()

app = mcp.streamable_http_app()
app.add_middleware(ApiKeyMiddleware)


if __name__ == "__main__":
    uvicorn.run(app, host=settings.mcp_host, port=settings.mcp_port)
