"""连接已配置的远程 Streamable HTTP MCP 服务。"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from functools import partial
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from ..config import REMOTE_MCP_TOKEN_SETTING, REMOTE_MCP_URL_SETTING, ConfigError, read_settings
from ..tools.types import Tool
from .tools import MCP_TIMEOUT_SECONDS, REMOTE_MCP_TOOL_PREFIX, discover_tools

if TYPE_CHECKING:
    from httpx import Response
    from mcp import ClientSession


def _validate_endpoint(endpoint: str) -> None:
    """只接受显式配置的 HTTPS 服务入口。"""
    try:
        url = urlsplit(endpoint)
        valid = bool(
            url.scheme == "https" and url.hostname and not url.fragment
            and url.username is None and url.password is None
            and (url.port is None or 1 <= url.port <= 65535)
            and not any(character.isspace() or not character.isprintable() or character == "\\" for character in endpoint)
        )
    except ValueError:
        valid = False
    if not valid:
        raise ConfigError("请在 STEPBOT_MCP_REMOTE_URL 填写有效的 HTTPS MCP 服务地址。")


async def _reject_redirect(response: "Response") -> None:
    """要求配置最终服务地址，防止带凭据的请求被重定向。"""
    if 300 <= response.status_code < 400:
        response.raise_for_status()


@asynccontextmanager
async def _session(endpoint: str, token: str) -> "AsyncIterator[ClientSession]":
    """用独立 HTTP 客户端建立 MCP 会话，退出时关闭连接。"""
    from httpx import AsyncClient
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    headers = {"Authorization": f"Bearer {token}"} if token else {}
    async with AsyncClient(
        headers=headers, timeout=MCP_TIMEOUT_SECONDS, follow_redirects=False, trust_env=False,
        event_hooks={"response": [_reject_redirect]},
    ) as client:
        async with streamable_http_client(endpoint, http_client=client) as (reader, writer, _):
            async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=MCP_TIMEOUT_SECONDS)) as session:
                await session.initialize()
                yield session


def discover_remote_tools() -> tuple[Tool, ...]:
    """读取端点及可选令牌，发现服务提供的工具。"""
    settings = read_settings({REMOTE_MCP_URL_SETTING: "", REMOTE_MCP_TOKEN_SETTING: ""})
    endpoint = settings[REMOTE_MCP_URL_SETTING].strip()
    token = settings[REMOTE_MCP_TOKEN_SETTING].strip()
    _validate_endpoint(endpoint)
    if any(not 33 <= ord(character) <= 126 for character in token):
        raise ConfigError("STEPBOT_MCP_REMOTE_TOKEN 应为不带空格的 Bearer 令牌。")
    return discover_tools(partial(_session, endpoint, token), label="远程", prefix=REMOTE_MCP_TOOL_PREFIX)
