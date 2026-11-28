"""验证扩展服务的启动、正常退出和失败时的资源回收。"""

import json
import shutil
import sys
import unittest
from contextlib import contextmanager, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import enumerate as list_threads
from time import monotonic, sleep
from unittest.mock import Mock, patch

import main
from stepbot import config
from stepbot.cli import app
from stepbot.extensions.services import run_services
from stepbot.tools import workspace


class ExtensionServiceTests(unittest.TestCase):
    def test_heartbeat_runs_while_terminal_is_open_and_stops_on_exit(self) -> None:
        source = Path(__file__).resolve().parents[1] / "extensions" / "heartbeat.py"
        project = Path(self.enterContext(TemporaryDirectory()))
        (project / "extensions").mkdir()
        shutil.copyfile(source, project / "extensions" / "heartbeat.py")
        log = project / ".stepbot-logs" / "extension-heartbeat.jsonl"
        recurring_store = Mock()
        recurring_store.earliest.return_value = None

        def exit_after_heartbeat(prompt):
            deadline = monotonic() + 8
            while monotonic() < deadline:
                if '"event": "heartbeat"' in log.read_text(encoding="utf-8"):
                    return "/exit"
                sleep(0.02)
            self.fail("后台心跳没有写入日志。")

        with (
            patch.object(sys, "argv", ["main.py"]),
            patch.dict("os.environ", {config.PYTHON_EXTENSIONS_SETTING: "heartbeat"}),
            patch.object(config, "_read_env_file", return_value=None),
            patch.object(workspace, "WORKSPACE_ROOT", project),
            patch.object(app.ModelClient, "from_env"),
            patch.object(app, "SessionStore", return_value=Mock()),
            patch.object(app, "MemoryStore", return_value=None),
            patch.object(app, "DocumentIndex", return_value=None),
            patch.object(app, "GraphStore", return_value=None),
            patch.object(app, "RecurringStore", return_value=recurring_store),
            patch.object(app, "TaskStore", return_value=Mock(claim=Mock(return_value=None))),
            patch("builtins.input", side_effect=exit_after_heartbeat),
            redirect_stdout(StringIO()) as captured,
        ):
            self.assertEqual(main.main(), 0)

        entries = [json.loads(line)["event"] for line in log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual((entries[0], entries[-1]), ("started", "stopped"))
        self.assertIn("heartbeat", entries[1:-1])
        self.assertFalse(any(thread.name == "stepbot-heartbeat" for thread in list_threads()))
        self.assertIn("后台服务已注册", captured.getvalue())
        self.assertNotIn("heartbeat", captured.getvalue())

    def test_lifecycle_unwinds_on_interrupt_and_partial_start_failure(self) -> None:
        calls = []

        @contextmanager
        def service(name):
            calls.append(f"start {name}")
            try:
                yield
            finally:
                calls.append(f"stop {name}")

        def failing():
            raise OSError("启动失败")

        with self.assertRaises(KeyboardInterrupt):
            with run_services((("first", lambda: service("first")), ("second", lambda: service("second")))):
                raise KeyboardInterrupt
        self.assertEqual(calls, ["start first", "start second", "stop second", "stop first"])
        calls.clear()
        with self.assertRaisesRegex(config.ConfigError, "无法启动扩展 broken"):
            with run_services((("first", lambda: service("first")), ("broken", failing))):
                self.fail("第二个扩展启动失败后不应进入终端。")
        self.assertEqual(calls, ["start first", "stop first"])
