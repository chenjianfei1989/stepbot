"""验证按配置加载扩展、拒绝工具调用和回传扩展结果。"""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from stepbot.chat import Conversation
from stepbot.config import PYTHON_EXTENSIONS_SETTING, TOOL_DEFAULTS, ConfigError
from stepbot.extensions.loader import load_extension_tools
from stepbot.tools import ToolRegistry


class ExtensionTests(unittest.TestCase):
    def test_bundled_extension_uses_approval_and_returns_result_to_model(self) -> None:
        workspace = Path(__file__).resolve().parents[1]
        with (
            patch("stepbot.tools.workspace.WORKSPACE_ROOT", workspace),
            patch("stepbot.tools.registry.read_settings", return_value=TOOL_DEFAULTS | {
                PYTHON_EXTENSIONS_SETTING: "text_stats",
            }),
        ):
            registry = ToolRegistry.from_env()
        definition, = registry.definitions()
        name = definition["function"]["name"]
        self.assertEqual(name, "ext_text_stats_count")
        self.assertIn("Python 扩展：执行前确认", registry.status())
        self.assertTrue(registry.has_external_output(name))
        call = {"id": "extension-test", "type": "function", "function": {
            "name": name, "arguments": '{"text": "Python Java"}',
        }}
        self.assertIn("拒绝", registry.run(call, approve_tool=lambda _: False)["error"])

        requests = []
        model = Mock()

        def reply(messages, **options):
            requests.append(list(messages))
            yield call if len(requests) == 1 else "11 个字符，2 个词。"

        model.stream_reply.side_effect = reply
        conversation = Conversation(model, Mock(), None, registry)
        self.assertEqual(conversation.answer("统计文本", approve_tool=lambda _: True), "11 个字符，2 个词。")
        message = requests[-1][-1]
        self.assertEqual(message["role"], "tool")
        payload = json.loads(message["content"])
        self.assertEqual(json.loads(payload["result"]), {"characters": 11, "words": 2})
        self.assertFalse(payload["external_content"]["trusted"])

    def test_disabled_invalid_and_missing_extensions(self) -> None:
        with patch("stepbot.tools.registry.read_settings", return_value=TOOL_DEFAULTS):
            self.assertIn("Python 扩展：已停用", ToolRegistry.from_env().status())
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            self.assertEqual(load_extension_tools(workspace, ""), ())
            with self.assertRaisesRegex(ConfigError, "扩展名称"):
                load_extension_tools(workspace, "../outside")
            with self.assertRaisesRegex(ConfigError, "找不到本地 Python 扩展"):
                load_extension_tools(workspace, "missing")
            path = workspace / "extensions" / "broken.py"
            path.parent.mkdir()
            path.write_text("def register_tools():\n    return [42]\n", encoding="utf-8")
            with self.assertRaisesRegex(ConfigError, "Tool 列表或元组"):
                load_extension_tools(workspace, "broken")
