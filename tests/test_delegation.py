"""验证主 Agent 委派、专用工具权限以及结果回传。"""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from stepbot.chat import Conversation
from stepbot.config import CALCULATOR_SETTING, DELEGATION_SETTING, TOOL_DEFAULTS, ConfigError
from stepbot.model import ModelClient
from stepbot.tools import ToolRegistry, workspace


def tool_call(name, **arguments):
    return {"id": name, "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}


class DelegationTests(unittest.TestCase):
    def setUp(self):
        self.workspace = Path(self.enterContext(TemporaryDirectory()))
        pack = self.workspace / "prompts" / "math"
        pack.mkdir(parents=True)
        (pack / "pack.toml").write_text('base = "base.md"', encoding="utf-8")
        (pack / "base.md").write_text("独立的算术提示词", encoding="utf-8")
        self.manifest = self.workspace / "agents.toml"
        self.manifest.write_text(
            '[agents.math]\ndescription = "核算"\nprofile = "specialist"\nprompt_pack = "math"\ntools = ["calculator"]',
            encoding="utf-8",
        )

    def registry(self, *, calculator="ask"):
        settings = TOOL_DEFAULTS | {DELEGATION_SETTING: "ask", CALCULATOR_SETTING: calculator}
        with (
            patch("stepbot.tools.setup.read_settings", return_value=settings),
            patch.object(workspace, "WORKSPACE_ROOT", self.workspace),
        ):
            return ToolRegistry.from_env()

    def test_main_agent_delegates_and_summarizes_with_separate_context(self):
        specialist = Mock()
        specialist.stream_reply.side_effect = [
            iter_tool(tool_call("calculator", operation="multiply", left="123.45", right="6")),
            iter_tool("核对结果为 740.7"),
        ]
        main = Mock()
        main.stream_reply.side_effect = [
            iter_tool(tool_call("delegate_task", agent="math", task="核对 123.45 乘 6")),
            iter_tool("math 核对结果是 740.7。"),
        ]
        sessions = Mock()
        sessions.load.return_value = [{"role": "user", "content": "历史消息"}]
        conversation = Conversation(main, sessions, "session", self.registry())
        approve = Mock(return_value=True)

        with patch.object(ModelClient, "from_env", return_value=specialist) as create:
            result = conversation.answer("请委派核对", approve_tool=approve)
        self.assertEqual(result, "math 核对结果是 740.7。")
        create.assert_called_once_with("specialist")
        approvals = [call.args[0] for call in approve.call_args_list]
        self.assertEqual([item.action for item in approvals], [
            "委派给 math（模型配置 specialist）", "调用工具 calculator",
        ])
        self.assertEqual(approvals[0].preview_text, "核对 123.45 乘 6")

        child_messages = specialist.stream_reply.call_args_list[0].args[0]
        self.assertIn("独立的算术提示词", child_messages[0]["content"])
        self.assertEqual(child_messages[1], {"role": "user", "content": "核对 123.45 乘 6"})
        self.assertEqual(specialist.stream_reply.call_args_list[0].kwargs["tools"][0]["function"]["name"], "calculator")
        self.assertEqual(json.loads(child_messages[-1]["content"]), {"result": "740.7"})
        parent_tool_message = json.loads(main.stream_reply.call_args_list[1].args[0][-1]["content"])
        self.assertEqual(json.loads(parent_tool_message["result"])["reply"], "核对结果为 740.7")
        self.assertFalse(parent_tool_message["external_content"]["trusted"])

    def test_rejecting_delegation_skips_specialist_request(self):
        registry = self.registry()
        with patch.object(ModelClient, "from_env") as create:
            result = registry.run(
                tool_call("delegate_task", agent="math", task="核对"), approve_tool=lambda proposal: False,
            )
        self.assertIn("用户已拒绝", result["error"])
        create.assert_not_called()

    def test_invalid_tool_and_disabled_tool_are_enforced(self):
        self.assertFalse(self.registry(calculator="deny").subset(("calculator",)).enabled)
        self.manifest.write_text(
            self.manifest.read_text(encoding="utf-8").replace('"calculator"', '"run_shell"'), encoding="utf-8",
        )
        with self.assertRaisesRegex(ConfigError, "仅支持 calculator 和 current_datetime"):
            self.registry()


def iter_tool(*items):
    yield from items
