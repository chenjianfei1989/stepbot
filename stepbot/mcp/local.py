"""使用 MCP 的 stdio 传输发现和调用项目自带的服务。"""

import asyncio
import json
import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from ..config import ConfigError
from ..tools.types import Tool, ToolContext, ToolError

if TYPE_CHECKING:
    from mcp import ClientSession
    from mcp.types import Tool as MCPTool


LOCAL_MCP_TOOL_PREFIX = "mcp_local_"
_TIMEOUT_SECONDS = 10


@asynccontextmanager
async def _session() -> "AsyncIterator[ClientSession]":
    """启动项目演示服务，完成 MCP 握手并在退出时回收进程。"""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    parameters = StdioServerParameters(
        command=sys.executable, args=["-I", "-B", str(Path(__file__).with_name("demo_server.py"))],
    )
    with open(os.devnull, "w", encoding="utf-8") as error_log:
        async with stdio_client(parameters, errlog=error_log) as (reader, writer):
            async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=_TIMEOUT_SECONDS)) as session:
                await session.initialize()
                yield session


async def _list_tools() -> "list[MCPTool]":
    """从本地服务读取工具定义。"""
    async with asyncio.timeout(_TIMEOUT_SECONDS), _session() as session:
        return (await session.list_tools()).tools


async def _call_tool(name: str, arguments: dict[str, object]) -> str:
    """调用 MCP 工具，将结构化结果或文本转换为工具结果。"""
    async with asyncio.timeout(_TIMEOUT_SECONDS), _session() as session:
        result = await session.call_tool(name, arguments=arguments)
    if result.isError:
        raise ToolError("本地 MCP 工具返回了错误，请检查参数。")
    if result.structuredContent is not None:
        return json.dumps(result.structuredContent, ensure_ascii=False)
    return "\n".join(item.text for item in result.content if item.type == "text")


def _run_tool(name: str, arguments: dict[str, object], context: ToolContext) -> str:
    """从 StepBot 的同步工具入口发起一次有时限的调用。"""
    if context.check_cancelled is not None:
        context.check_cancelled()
    try:
        output = asyncio.run(_call_tool(name, arguments))
    except ToolError:
        raise
    except Exception:
        raise ToolError("本地 MCP 工具调用失败，请检查服务是否能启动或响应。") from None
    if context.check_cancelled is not None:
        context.check_cancelled()
    return output


def discover_local_tools() -> tuple[Tool, ...]:
    """发现正在运行的演示服务工具，并沿用 StepBot 的权限和外部结果标记。"""
    try:
        available = asyncio.run(_list_tools())
    except ModuleNotFoundError as error:
        if error.name == "mcp":
            raise ConfigError("本地 MCP 需要可选依赖，请用 uv run --extra mcp python main.py 启动。") from None
        raise ConfigError("无法加载本地 MCP 组件。") from None
    except Exception:
        raise ConfigError("无法发现本地 MCP 工具，请检查演示服务是否能启动或响应。") from None
    tools = []
    for item in available:
        properties = item.inputSchema.get("properties", {})
        required = item.inputSchema.get("required", [])
        tools.append(Tool(
            name=f"{LOCAL_MCP_TOOL_PREFIX}{item.name}",
            description=item.description or item.name,
            properties=properties,
            handler=partial(_run_tool, item.name),
            optional_parameters=tuple(name for name in properties if name not in required),
            max_argument_chars=8192,
            external_output=True,
        ))
    return tuple(tools)
