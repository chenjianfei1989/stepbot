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
from stepbot.tools import ToolRegistry, workspace


class ExtensionServiceTests(unittest.TestCase):
    def test_heartbeat_runs_while_terminal_is_open_and_stops_on_exit(self) -> None:
        """验证普通终端运行期间产生心跳，退出后线程会结束。"""
        source = Path(__file__).resolve().parents[1] / "extensions" / "heartbeat.py"
        project = Path(self.enterContext(TemporaryDirectory()))
        (project / "extensions").mkdir()
        shutil.copyfile(source, project / "extensions" / "heartbeat.py")
        log = project / "persistent-data" / ".stepbot-logs" / "extension-heartbeat.jsonl"
        recurring_store = Mock()
        recurring_store.earliest.return_value = None

        def exit_after_heartbeat(prompt):
            """等待扩展写出一次心跳，再模拟用户输入退出命令。"""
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
            patch("stepbot.paths.LOG_DIR", log.parent),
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

    def test_interactive_exit_requests_both_stops_before_joining(self) -> None:
        """验证普通终端先发出两类停止通知，再等待后台线程与扩展退出。"""
        events = []

        @contextmanager
        def running(name):
            """用上下文管理器记录后台服务的回收顺序。"""
            try:
                yield
            finally:
                events.append(f"join {name}")

        recurring = Mock(running=lambda: running("recurring"), request_stop=lambda: events.append("stop recurring"))
        tasks = Mock(running=lambda: running("tasks"), request_stop=lambda: events.append("stop tasks"))
        with (
            patch.object(sys, "argv", ["main.py"]),
            patch.object(app, "load_prompt_pack", return_value=()),
            patch.object(app.ModelClient, "from_env"),
            patch.object(app.ToolRegistry, "from_env", return_value=ToolRegistry(services=((
                "extension", lambda: running("extension"),
            ),))),
            patch.object(app, "SessionStore"),
            patch.object(app, "MemoryStore"),
            patch.object(app, "DocumentIndex"),
            patch.object(app, "GraphStore"),
            patch.object(app, "_load_background_jobs", return_value=(recurring, tasks)),
            patch("builtins.input", return_value="/exit"),
            redirect_stdout(StringIO()),
        ):
            self.assertEqual(main.main(), 0)
        self.assertEqual(events, ["stop tasks", "stop recurring", "join tasks", "join recurring", "join extension"])

    def test_lifecycle_unwinds_on_interrupt_and_partial_start_failure(self) -> None:
        """验证中断和启动部分失败都会按逆序回收已启动服务。"""
        calls = []

        @contextmanager
        def service(name):
            """为测试记录某个扩展服务的启动和停止。"""
            calls.append(f"start {name}")
            try:
                yield
            finally:
                calls.append(f"stop {name}")

        def failing():
            """模拟扩展服务在启动阶段报出错误。"""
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
