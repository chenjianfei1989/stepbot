"""验证本地 MCP 的发现、审批和结果回传。"""

import json
import unittest
from importlib.util import find_spec
from unittest.mock import Mock, patch

from stepbot.conversation.chat import Conversation
from stepbot.config import LOCAL_MCP_SETTING, TOOL_DEFAULTS
from stepbot.tools import ToolRegistry


_TOOL_NAME = "mcp_local_word_count"


class LocalMCPTests(unittest.TestCase):
    def test_disabled_mcp_does_not_start_discovery(self) -> None:
        """验证禁用本地 MCP 时不会启动工具发现。"""
        with (
            patch("stepbot.tools.setup.read_settings", return_value=TOOL_DEFAULTS),
            patch("stepbot.mcp.local.discover_local_tools") as discover,
        ):
            registry = ToolRegistry.from_env()
        self.assertRegex(registry.status(240), r"(?m)^已停用 +│ .*本地 MCP")
        discover.assert_not_called()

    @unittest.skipUnless(find_spec("mcp"), "需要可选 MCP 依赖")
    def test_discovers_and_calls_real_server_then_sends_result_to_model(self) -> None:
        """启动自带的 MCP 测试服务，验证发现、执行和结果回传。"""
        settings = TOOL_DEFAULTS | {LOCAL_MCP_SETTING: "ask"}
        with patch("stepbot.tools.setup.read_settings", return_value=settings):
            registry = ToolRegistry.from_env()
        self.assertRegex(registry.status(240), r"(?m)^执行前确认 +│ .*本地 MCP")
        definition, = registry.definitions()
        self.assertEqual(definition["function"]["name"], _TOOL_NAME)
        self.assertEqual(definition["function"]["parameters"]["required"], ["text"])
        self.assertTrue(registry.has_external_output(_TOOL_NAME))
        call = {
            "id": "mcp-demo", "type": "function",
            "function": {"name": _TOOL_NAME, "arguments": '{"text": "Python Java MCP"}'},
        }
        self.assertIn("拒绝", registry.run(call, approve_tool=lambda proposal: False)["error"])

        model, sessions = Mock(), Mock()
        requests = []

        def reply(messages, **options):
            """模拟模型首次提出 MCP 调用，再根据接到的结果回答。"""
            requests.append(list(messages))
            if len(requests) == 1:
                yield call
            else:
                yield "共 3 个词。"

        model.stream_reply.side_effect = reply
        conversation = Conversation(model, sessions, None, registry)
        self.assertEqual(conversation.answer("统计词数", approve_tool=lambda proposal: True), "共 3 个词。")
        tool_message = requests[-1][-1]
        self.assertEqual(tool_message["role"], "tool")
        self.assertEqual(tool_message["tool_call_id"], "mcp-demo")
        payload = json.loads(tool_message["content"])
        self.assertEqual(json.loads(payload["result"]), {"word_count": 3})
        self.assertFalse(payload["external_content"]["trusted"])
