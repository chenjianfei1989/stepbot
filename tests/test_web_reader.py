"""验证公开网页读取的正文提取、访问边界和权限。"""

import io
import json
import socket
import unittest
from http.client import HTTPMessage
from unittest.mock import call, patch

from stepbot.config import TOOL_DEFAULTS, WEB_SETTING
from stepbot.model import ToolCall
from stepbot.tools import READ_WEB_PAGE, ToolActivity, ToolError, ToolRegistry
from stepbot.tools.web_reader import MAX_BODY_BYTES, MAX_TEXT_CHARACTERS, fetch_public_document


URL = "https://example.org/docs"
PUBLIC_ADDRESS = ("93.184.216.34", 443)
READER = "stepbot.tools.web_reader"


def _web_call(url: str = URL) -> ToolCall:
    """构造用于测试的网页读取调用。"""
    return {
        "id": "web-test",
        "type": "function",
        "function": {"name": READ_WEB_PAGE.name, "arguments": json.dumps({"url": url})},
    }


class _Response(io.BytesIO):
    def __init__(self, body: bytes = b"", *, status: int = 200, **headers: str) -> None:
        """保存模拟 HTTP 响应的内容和头部。"""
        super().__init__(body)
        self.status = status
        self.headers = HTTPMessage()
        for key, value in headers.items():
            self.headers[key.replace("_", "-")] = value

    def getheader(self, name: str, default: str | None = None) -> str | None:
        """按名称返回模拟响应头。"""
        return self.headers.get(name, default)


class WebReaderTests(unittest.TestCase):
    def setUp(self) -> None:
        """准备网页读取测试所需的工具配置。"""
        self.registry = ToolRegistry(READ_WEB_PAGE)

    def test_html_redirect_returns_final_url_and_visible_text(self) -> None:
        """验证跟随 HTML 重定向后返回最终地址和可见文本。"""
        html = "<title>示例</title><script>hidden</script><p>你好 &amp; 欢迎</p>"
        with (
            patch(f"{READER}._resolve", return_value=[(socket.AF_INET, PUBLIC_ADDRESS)]) as resolve,
            patch(f"{READER}._PublicConnection") as connect,
        ):
            connection = connect.return_value
            connection.getresponse.side_effect = [
                _Response(status=302, Location="/article"),
                _Response(html.encode(), Content_Type="text/html; charset=UTF-8"),
            ]
            outcome = self.registry.run(_web_call())
        page = json.loads(outcome["result"])
        self.assertEqual(page, {
            "url": "https://example.org/article", "text": "示例\n你好 & 欢迎", "truncated": False,
        })
        self.assertEqual([request.args[1] for request in connection.request.call_args_list], ["/docs", "/article"])
        self.assertEqual([entry.args[0].url for entry in resolve.call_args_list], [URL, page["url"]])
        self.assertEqual(connection.finish.call_count, 2)
        self.assertIn("已读取网页", str(ToolActivity(READ_WEB_PAGE.name, outcome)))
        self.assertTrue(self.registry.has_external_output(READ_WEB_PAGE.name))

    def test_body_and_character_limits(self) -> None:
        """验证响应体和可见文本各自的长度上限。"""
        reply = _Response(b"x" * (MAX_BODY_BYTES + 32), Content_Type="text/plain")
        with (
            patch(f"{READER}._resolve"),
            patch(f"{READER}._PublicConnection") as connect,
            patch.object(reply, "read1", wraps=reply.read1) as read,
        ):
            connect.return_value.getresponse.return_value = reply
            outcome = self.registry.run(_web_call())
        self.assertTrue(reply.closed)
        self.assertEqual(read.call_args_list[-1], call(1))
        self.assertEqual(sum(entry.args[0] for entry in read.call_args_list), MAX_BODY_BYTES + 1)
        self.assertEqual(len(json.loads(outcome["result"])["text"]), MAX_TEXT_CHARACTERS)
        self.assertIn("正文已截断", str(ToolActivity(READ_WEB_PAGE.name, outcome)))

    def test_rejects_non_public_dns_answer_and_redirect(self) -> None:
        """验证网页读取拒绝解析到非公网地址的初始地址和重定向。"""
        with (
            patch(f"{READER}.socket.getaddrinfo", return_value=[
                (socket.AF_INET, socket.SOCK_STREAM, 0, "", PUBLIC_ADDRESS),
                (socket.AF_INET, socket.SOCK_STREAM, 0, "", ("127.0.0.1", 443)),
            ]),
            patch(f"{READER}._PublicConnection") as connect,
        ):
            self.assertIn("非公网", self.registry.run(_web_call())["error"])
            connect.assert_not_called()
        with patch(f"{READER}._resolve") as resolve, patch(f"{READER}._PublicConnection") as connect:
            connect.return_value.getresponse.return_value = _Response(status=302, Location="http://127.0.0.1/")
            self.assertIn("公网地址", self.registry.run(_web_call())["error"])
            resolve.assert_called_once()
            connect.assert_called_once()

    def test_https_download_does_not_follow_http_redirect(self) -> None:
        """验证 HTTPS 下载拒绝跳转到 HTTP。"""
        with patch(f"{READER}._resolve") as resolve, patch(f"{READER}._PublicConnection") as connect:
            connect.return_value.getresponse.return_value = _Response(
                status=302, Location="http://example.org/SKILL.md",
            )
            with self.assertRaisesRegex(ToolError, "只接受 HTTPS"):
                fetch_public_document(URL, None, media_types=("text/plain",), max_bytes=1024, https_only=True)
            resolve.assert_called_once()
            connect.assert_called_once()

    def test_timeout_and_unsupported_document(self) -> None:
        """验证请求超时和不支持的文档类型的处理。"""
        with patch(f"{READER}._resolve", side_effect=TimeoutError):
            self.assertIn("超时", self.registry.run(_web_call())["error"])
        with patch(f"{READER}._resolve"), patch(f"{READER}._PublicConnection") as connect:
            response = _Response(b"data", Content_Type="application/pdf")
            connect.return_value.getresponse.return_value = response
            with patch.object(response, "read1") as read:
                self.assertIn("只支持", self.registry.run(_web_call())["error"])
                read.assert_not_called()

    def test_permissions_are_checked_before_fetching(self) -> None:
        """验证读取网页之前先检查工具权限。"""
        with patch(f"{READER}._fetch_page") as fetch:
            for permission, state in (("deny", "已停用"), ("ask", "执行前确认"), ("allow", "已启用")):
                with self.subTest(permission=permission), patch(
                    "stepbot.tools.setup.read_settings", return_value=TOOL_DEFAULTS | {WEB_SETTING: permission},
                ):
                    registry = ToolRegistry.from_env()
                    self.assertRegex(registry.status(240), rf"(?m)^{state} +│ .*网页读取")
                    self.assertEqual(registry.enabled, permission != "deny")
                    if permission == "ask":
                        outcome = registry.run(_web_call(), approve_tool=lambda _: False)
                        self.assertIn("用户已拒绝", outcome["error"])
            fetch.assert_not_called()
