"""验证按配置加载扩展、拒绝工具调用和回传扩展结果。"""

import json
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from stepbot.conversation.chat import Conversation
from stepbot.config import PYTHON_EXTENSIONS_SETTING, TOOL_DEFAULTS, ConfigError
from stepbot.extensions.events import ExtensionEvent
from stepbot.extensions.loader import load_extensions
from stepbot.model import ModelError
from stepbot.tools import ToolRegistry


class ExtensionTests(unittest.TestCase):
    def test_bundled_extension_uses_approval_and_returns_result_to_model(self) -> None:
        """验证内置扩展工具先请求审批，再把执行结果交回模型。"""
        workspace = Path(__file__).resolve().parents[1]
        with (
            patch("stepbot.tools.workspace.WORKSPACE_ROOT", workspace),
            patch("stepbot.tools.setup.read_settings", return_value=TOOL_DEFAULTS | {
                PYTHON_EXTENSIONS_SETTING: "text_stats",
            }),
        ):
            registry = ToolRegistry.from_env()
        definition, = registry.definitions()
        name = definition["function"]["name"]
        self.assertEqual(name, "ext_text_stats_count")
        self.assertRegex(registry.status(240), r"(?m)^执行前确认 +│ .*Python 扩展")
        self.assertTrue(registry.has_external_output(name))
        call = {"id": "extension-test", "type": "function", "function": {
            "name": name, "arguments": '{"text": "Python Java"}',
        }}
        self.assertIn("拒绝", registry.run(call, approve_tool=lambda _: False)["error"])

        requests = []
        model = Mock()

        def reply(messages, **options):
            """先发出扩展工具调用，再根据工具结果构造测试回复。"""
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
        """验证禁用、名称非法和缺少注册入口等配置都按规定处理。"""
        with patch("stepbot.tools.setup.read_settings", return_value=TOOL_DEFAULTS):
            self.assertRegex(ToolRegistry.from_env().status(240), r"(?m)^已停用 +│ .*Python 扩展")
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            self.assertEqual(load_extensions(workspace, "").tools, ())
            with self.assertRaisesRegex(ConfigError, "扩展名称"):
                load_extensions(workspace, "../outside")
            with self.assertRaisesRegex(ConfigError, "找不到本地 Python 扩展"):
                load_extensions(workspace, "missing")
            path = workspace / "extensions" / "broken.py"
            path.parent.mkdir()
            path.write_text("def register_tools():\n    return [42]\n", encoding="utf-8")
            with self.assertRaisesRegex(ConfigError, "Tool 列表或元组"):
                load_extensions(workspace, "broken")
            path.write_text('def register_events():\n    return {"unknown": print}\n', encoding="utf-8")
            with self.assertRaisesRegex(ConfigError, "已知事件名"):
                load_extensions(workspace, "broken")

    def test_event_only_extension_logs_turn_and_tool_without_message_content(self) -> None:
        """验证只订阅事件的扩展能记录会话和工具元数据。"""
        source_root = Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            (workspace / "extensions").mkdir()
            log_dir = workspace / "persistent-data" / ".stepbot-logs"
            shutil.copyfile(source_root / "extensions/event_logger.py", workspace / "extensions/event_logger.py")
            settings = TOOL_DEFAULTS | {PYTHON_EXTENSIONS_SETTING: "event_logger,text_stats"}
            shutil.copyfile(source_root / "extensions/text_stats.py", workspace / "extensions/text_stats.py")
            with (
                patch("stepbot.tools.workspace.WORKSPACE_ROOT", workspace),
                patch("stepbot.tools.setup.read_settings", return_value=settings),
                patch("stepbot.paths.LOG_DIR", log_dir),
            ):
                registry = ToolRegistry.from_env()
            calls = [{"id": "demo", "type": "function", "function": {
                "name": "ext_text_stats_count", "arguments": '{"text":"Python Java"}',
            }}]
            model, sessions = Mock(), Mock()
            sessions.create.return_value = "event-demo"

            def reply(messages, **options):
                """按顺序发出一次工具请求和最终测试回复。"""
                yield calls.pop(0) if calls else "回复正文标记"

            model.stream_reply.side_effect = reply
            conversation = Conversation(model, sessions, None, registry)
            conversation.answer("用户文本标记", approve_tool=lambda _: False)

            log = (log_dir / "extension-events.jsonl").read_text(encoding="utf-8")
            entries = [json.loads(line) for line in log.splitlines()]
            self.assertEqual([entry["name"] for entry in entries], ["turn_started", "tool_finished", "turn_saved"])
            self.assertEqual({entry["session_id"] for entry in entries}, {"event-demo"})
            self.assertFalse(entries[1]["success"])
            self.assertEqual(entries[1]["tool_name"], "ext_text_stats_count")
            for private_text in ("用户文本标记", "回复正文标记", "Python Java"):
                self.assertNotIn(private_text, log)

    def test_callback_failure_does_not_block_next_subscriber(self) -> None:
        """验证前一个事件订阅回调抛出异常后，后续回调仍可收到事件。"""
        recorder = Mock()
        failing = Mock(side_effect=RuntimeError)
        registry = ToolRegistry(subscriptions=(
            ("turn_started", failing), ("turn_started", recorder), ("turn_saved", recorder),
        ))
        model, sessions = Mock(), Mock()
        sessions.create.return_value = "event-demo"
        model.stream_reply.side_effect = ModelError("模型不可用")
        conversation = Conversation(model, sessions, None, registry)
        with self.assertRaisesRegex(ModelError, "模型不可用"):
            conversation.answer("问题")
        recorder.assert_called_once_with(ExtensionEvent("turn_started", "event-demo"))
        sessions.append_turn.assert_not_called()
