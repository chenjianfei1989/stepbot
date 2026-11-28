"""把 MCP 工具定义和结果接入 StepBot 的同步工具接口。"""

import asyncio
import json
import re
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from functools import partial
from typing import TYPE_CHECKING

from ..config import ConfigError
from ..tools.types import Tool, ToolContext, ToolError

if TYPE_CHECKING:
    from mcp import ClientSession
    from mcp.types import Tool as MCPTool


MCP_TIMEOUT_SECONDS = 10
REMOTE_MCP_TOOL_PREFIX = "mcp_remote_"
SessionFactory = Callable[[], AbstractAsyncContextManager["ClientSession"]]
_TOOL_NAME = re.compile(r"[a-zA-Z0-9_-]{1,64}")


async def _list_tools(connect: SessionFactory) -> "list[MCPTool]":
    """按服务端游标读取各页工具定义。"""
    async with asyncio.timeout(MCP_TIMEOUT_SECONDS), connect() as session:
        listing = await session.list_tools()
        tools = list(listing.tools)
        cursors = set()
        while listing.nextCursor:
            cursor = listing.nextCursor
            if cursor in cursors:
                raise ValueError("MCP 工具列表游标重复。")
            cursors.add(cursor)
            listing = await session.list_tools(cursor)
            tools.extend(listing.tools)
        return tools


async def _call_tool(connect: SessionFactory, name: str, arguments: dict[str, object]) -> str:
    """读取 MCP 工具的结构化结果或文本结果。"""
    async with asyncio.timeout(MCP_TIMEOUT_SECONDS), connect() as session:
        result = await session.call_tool(name, arguments=arguments)
    if result.isError:
        raise ToolError("MCP 工具返回了错误，请检查参数。")
    if result.structuredContent is not None:
        return json.dumps(result.structuredContent, ensure_ascii=False)
    return "\n".join(item.text for item in result.content if item.type == "text")


def _run_tool(
    connect: SessionFactory, label: str, name: str, arguments: dict[str, object], context: ToolContext,
) -> str:
    """从同步入口调用 MCP，并把传输错误转换为工具错误。"""
    if context.check_cancelled is not None:
        context.check_cancelled()
    try:
        output = asyncio.run(_call_tool(connect, name, arguments))
    except ToolError:
        raise
    except Exception:
        raise ToolError(f"{label} MCP 工具调用失败，请检查服务是否能响应。") from None
    if context.check_cancelled is not None:
        context.check_cancelled()
    return output


def discover_tools(connect: SessionFactory, *, label: str, prefix: str) -> tuple[Tool, ...]:
    """发现服务端工具，并保留参数约束和外部内容标记。"""
    try:
        available = asyncio.run(_list_tools(connect))
    except ModuleNotFoundError as error:
        if error.name in ("mcp", "httpx"):
            raise ConfigError(f"{label} MCP 需要可选依赖，请用 uv run --extra mcp python main.py 启动。") from None
        raise ConfigError(f"无法加载{label} MCP 组件。") from None
    except Exception:
        raise ConfigError(f"无法发现{label} MCP 工具，请检查服务地址、网络和凭据。") from None
    tools = {}
    for item in available:
        name = prefix + re.sub(r"[^a-zA-Z0-9_-]", "_", item.name)
        if not _TOOL_NAME.fullmatch(name) or name in tools or item.inputSchema.get("type") != "object":
            raise ConfigError(f"{label} MCP 返回了无法注册的工具名称或参数定义。")
        tools[name] = Tool(
            name=name, description=item.description or item.name, properties={},
            handler=partial(_run_tool, connect, label, item.name),
            max_argument_chars=8192, external_output=True, input_schema=item.inputSchema,
        )
    return tuple(tools.values())
