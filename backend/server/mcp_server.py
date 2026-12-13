"""MCP Server 实例：声明服务本身并注册全部工具。

工具分组：
- 任务：add_task / get_tasks / complete_task（名称和行为与第一阶段一致）
- 记忆：save_memory / search_memory / update_memory / delete_memory
- 画像：get_user_profile / update_user_profile / delete_user_profile
- 情绪：save_emotion_state / get_recent_emotion / clear_emotion_state

传输协议由 main.py 决定（Streamable HTTP，入口路径 /mcp）。
"""

from mcp.server.fastmcp import FastMCP

from config.settings import settings
from services.response import envelope_for
from tools.emotion_tools import register_tools as register_emotion_tools
from tools.memory_tools import register_tools as register_memory_tools
from tools.profile_tools import register_tools as register_profile_tools
from tools.task_tools import register_tools as register_task_tools


class LingBanFastMCP(FastMCP):
    """统一返回结构的兜底一层。

    FastMCP 会在**进入工具函数之前**按 inputSchema 校验参数，
    校验失败时框架直接抛异常并返回纯文本。这里把它也翻译成
    {success:false, data, message, error_code}，做到"任何失败形状一致"。
    """

    async def call_tool(self, name, arguments):
        try:
            return await super().call_tool(name, arguments)
        except Exception as exc:  # noqa: BLE001 - 兜底翻译
            return envelope_for(exc)


mcp = LingBanFastMCP(
    "LingBan",
    instructions=(
        "灵伴的智能桌宠后端服务。"
        "任务：add_task / get_tasks / complete_task；"
        "长期记忆：save_memory / search_memory / update_memory / delete_memory；"
        "用户画像：get_user_profile / update_user_profile / delete_user_profile；"
        "情绪状态：save_emotion_state / get_recent_emotion / clear_emotion_state。"
        "所有操作都必须传 user_id，且只会读写该用户自己的数据。"
        "新会话开始时建议先调用 get_user_profile 和 get_recent_emotion 了解用户。"
        "所有工具返回统一结构 {success, data, message, error_code}。"
    ),
    host=settings.mcp_host,
    port=settings.mcp_port,
)

register_task_tools(mcp)
register_memory_tools(mcp)
register_profile_tools(mcp)
register_emotion_tools(mcp)
