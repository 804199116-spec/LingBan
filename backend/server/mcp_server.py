"""MCP Server 实例：只负责声明服务本身，工具在 tools.task_tools 里注册。

传输协议由 main.py 决定（Streamable HTTP，入口路径 /mcp）。
"""

from mcp.server.fastmcp import FastMCP

from config.settings import settings
from tools.task_tools import register_tools

mcp = FastMCP(
    "LingBan",
    instructions=(
        "灵伴的任务管理服务。可以创建任务(add_task)、查询任务(get_tasks)、"
        "完成任务(complete_task)。所有操作都属于 user_id 指定的用户。"
    ),
    host=settings.mcp_host,
    port=settings.mcp_port,
)

register_tools(mcp)
