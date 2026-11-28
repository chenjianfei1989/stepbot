"""使用 MCP 的 stdio 传输发现和调用项目自带的服务。"""

import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import TYPE_CHECKING

from ..tools.types import Tool
from .tools import MCP_TIMEOUT_SECONDS, discover_tools

if TYPE_CHECKING:
    from mcp import ClientSession


LOCAL_MCP_TOOL_PREFIX = "mcp_local_"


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
            async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=MCP_TIMEOUT_SECONDS)) as session:
                await session.initialize()
                yield session


def discover_local_tools() -> tuple[Tool, ...]:
    """发现项目自带服务提供的工具。"""
    return discover_tools(_session, label="本地", prefix=LOCAL_MCP_TOOL_PREFIX)
