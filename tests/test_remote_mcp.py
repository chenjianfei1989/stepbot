"""验证远程 MCP 的 HTTP 协议、令牌传递和失败提示。"""

import json
import unittest
from contextlib import asynccontextmanager
from importlib.util import find_spec
from unittest.mock import Mock, patch

from stepbot.conversation.chat import Conversation
from stepbot.config import REMOTE_MCP_SETTING, REMOTE_MCP_TOKEN_SETTING, REMOTE_MCP_URL_SETTING
from stepbot.config import TOOL_DEFAULTS, ConfigError
from stepbot.mcp.remote import discover_remote_tools
from stepbot.tools import ToolRegistry


_URL = "https://mcp.example.invalid/mcp"
_TOKEN = "test-token-for-remote-mcp"
_TOOL = "mcp_remote_word_count"
_SETTINGS = TOOL_DEFAULTS | {
    REMOTE_MCP_SETTING: "ask", REMOTE_MCP_URL_SETTING: _URL, REMOTE_MCP_TOKEN_SETTING: _TOKEN,
}


class RemoteMCPTests(unittest.TestCase):
    def test_disabled_or_invalid_configuration_does_not_connect(self) -> None:
        """验证禁用远程 MCP 或配置不合法时不尝试连接。"""
        with (
            patch("stepbot.tools.setup.read_settings", return_value=TOOL_DEFAULTS),
            patch("stepbot.mcp.remote.discover_remote_tools") as discover,
        ):
            self.assertRegex(ToolRegistry.from_env().status(240), r"(?m)^已停用 +│ .*远程 MCP")
            discover.assert_not_called()
        with (
            patch("stepbot.mcp.remote.read_settings", return_value=_SETTINGS | {REMOTE_MCP_URL_SETTING: "http://example.invalid/mcp"}),
            patch("stepbot.mcp.remote.discover_tools") as discover,
            self.assertRaisesRegex(ConfigError, "HTTPS"),
        ):
            discover_remote_tools()
            discover.assert_not_called()

    @unittest.skipUnless(find_spec("mcp"), "需要可选 MCP 依赖")
    def test_http_transport_sends_token_to_server_and_returns_result_to_model(self) -> None:
        """验证 HTTP 传输发送令牌，并将远程工具结果交回模型。"""
        from httpx import ASGITransport, AsyncClient
        from mcp.server.fastmcp import FastMCP
        from mcp.server.transport_security import TransportSecuritySettings

        requests = []
        received = []

        @asynccontextmanager
        async def test_client(**options):
            """为测试创建连接本地 HTTP 服务的 MCP 客户端。"""
            server = FastMCP(
                "远程测试服务", stateless_http=True, json_response=True, log_level="ERROR",
                transport_security=TransportSecuritySettings(allowed_hosts=["mcp.example.invalid"]),
            )

            @server.tool()
            def word_count(text: str) -> dict[str, int]:
                """统计文本中的词。"""
                received.append(text)
                return {"word_count": len(text.split())}

            service = server.streamable_http_app()

            async def authenticated_service(scope, receive, send):
                """对本地测试服务收到的认证头进行校验并交给 MCP 处理。"""
                headers = dict(scope["headers"])
                requests.append(headers.get(b"authorization"))
                self.assertEqual(headers.get(b"authorization"), f"Bearer {_TOKEN}".encode())
                await service(scope, receive, send)

            async with server.session_manager.run():
                async with AsyncClient(transport=ASGITransport(app=authenticated_service), **options) as client:
                    yield client

        with (
            patch("stepbot.tools.setup.read_settings", return_value=_SETTINGS),
            patch("stepbot.mcp.remote.read_settings", return_value=_SETTINGS),
            patch("httpx.AsyncClient", side_effect=test_client),
        ):
            registry = ToolRegistry.from_env()
            self.assertRegex(registry.status(240), r"(?m)^执行前确认 +│ .*远程 MCP")
            definition, = registry.definitions()
            self.assertEqual(definition["function"]["name"], _TOOL)
            self.assertNotIn(_TOKEN, json.dumps(definition))
            call = {"id": "remote", "type": "function", "function": {
                "name": _TOOL, "arguments": '{"text":"Python Java MCP"}',
            }}
            self.assertIn("拒绝", registry.run(call, approve_tool=lambda _: False)["error"])
            self.assertFalse(received)
            model = Mock()
            messages_sent = []

            def reply(messages, **options):
                """模拟模型提出远程工具调用并接收工具回传结果。"""
                messages_sent.append(list(messages))
                yield call if len(messages_sent) == 1 else "3 个词。"

            model.stream_reply.side_effect = reply
            conversation = Conversation(model, Mock(), None, registry)
            self.assertEqual(conversation.answer("统计词数", approve_tool=lambda _: True), "3 个词。")

        self.assertEqual(received, ["Python Java MCP"])
        self.assertGreaterEqual(len(requests), 4)
        tool = messages_sent[-1][-1]
        self.assertEqual(tool["role"], "tool")
        payload = json.loads(tool["content"])
        self.assertEqual(json.loads(payload["result"]), {"word_count": 3})
        self.assertFalse(payload["external_content"]["trusted"])
        self.assertNotIn(_TOKEN, json.dumps(messages_sent))

    @unittest.skipUnless(find_spec("mcp"), "需要可选 MCP 依赖")
    def test_redirect_and_unreachable_server_produce_safe_config_error(self) -> None:
        """验证重定向和连接失败都会得到可显示的配置错误。"""
        from httpx import AsyncClient, ConnectError, MockTransport, Response

        for redirect in (True, False):
            with self.subTest(redirect=redirect):
                endpoints = []

                def endpoint(request):
                    """模拟给出重定向响应的 HTTP 入口。"""
                    endpoints.append(str(request.url))
                    if redirect:
                        return Response(307, headers={"Location": "https://other.example.invalid/mcp"})
                    raise ConnectError("测试服务不可达", request=request)

                with (
                    patch("stepbot.mcp.remote.read_settings", return_value=_SETTINGS),
                    patch("httpx.AsyncClient", side_effect=lambda **kwargs: AsyncClient(
                        transport=MockTransport(endpoint), **kwargs,
                    )),
                    self.assertRaisesRegex(ConfigError, "无法发现远程 MCP 工具") as failure,
                ):
                    discover_remote_tools()
                self.assertEqual(endpoints, [_URL])
                self.assertNotIn(_TOKEN, str(failure.exception))
