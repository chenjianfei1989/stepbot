"""验证定时提醒的终端命令、触发结果和取消。"""

import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from threading import enumerate as list_threads
from time import monotonic, sleep
from unittest.mock import Mock, patch

import main
from stepbot.cli import app
from stepbot.scheduling.commands import manage_schedule, parse_schedule_command
from stepbot.scheduling.scheduler import Scheduler
from stepbot.session import SessionError
from stepbot.tools import ToolRegistry


class SchedulerTests(unittest.TestCase):
    def test_terminal_creates_completes_and_cancels_without_model(self) -> None:
        """通过普通终端完成提醒创建、触发与取消，并确认没有调用模型。"""
        scheduler = Scheduler()
        recurring_store = Mock()
        recurring_store.earliest.return_value = None
        recurring_store.list_reminders.return_value = ()
        commands = iter((
            "/schedule add 60 later", "/schedule cancel 1",
            "/schedule add 1 检查 测试报告", "/schedule list",
            "/new", "/schedule show 2", "/exit",
        ))

        def read_input(_prompt):
            """按预定顺序提供终端命令，查询前等测试提醒触发。"""
            command = next(commands)
            if command == "/schedule show 2":
                timeout = monotonic() + 5
                while scheduler.get(2).state == "pending" and monotonic() < timeout:
                    sleep(0.01)
            return command

        with (
            patch.object(sys, "argv", ["main.py"]),
            patch.object(app, "load_prompt_pack", return_value=()),
            patch.object(app, "Scheduler", return_value=scheduler),
            patch.object(app, "RecurringStore", return_value=recurring_store),
            patch.object(app, "TaskStore", return_value=Mock(claim=Mock(return_value=None))),
            patch.object(app.ModelClient, "from_env") as model,
            patch.object(app.ToolRegistry, "from_env", return_value=ToolRegistry()),
            patch.object(app, "SessionStore", return_value=Mock()),
            patch.object(app, "MemoryStore", return_value=None),
            patch.object(app, "GraphStore", return_value=None),
            patch.object(app, "DocumentIndex", return_value=None),
            patch("builtins.input", side_effect=read_input),
            redirect_stdout(StringIO()) as output,
        ):
            self.assertEqual(main.main(), 0)
        self.assertIn("#1 已取消", output.getvalue())
        self.assertIn("#2 已完成", output.getvalue())
        self.assertIn("执行结果：检查 测试报告", output.getvalue())
        model.return_value.stream_reply.assert_not_called()
        self.assertFalse(any(thread.name == "stepbot-scheduler" for thread in list_threads()))
        self.assertIsNone(scheduler.get(1).finished_at)
        with self.assertRaisesRegex(SessionError, "已经结束"):
            scheduler.cancel(2)

    def test_scheduler_rejects_invalid_delays_ids_and_empty_messages(self) -> None:
        """验证无效延迟、编号和空提醒内容都能得到错误提示。"""
        scheduler = Scheduler()
        self.assertIsNone(parse_schedule_command("/scheduler"))
        for command in ("/schedule add 0 内容", "/schedule add 999999999 内容", "/schedule add 5", "/schedule show x"):
            with self.subTest(command=command), self.assertRaises(SessionError):
                manage_schedule(scheduler, parse_schedule_command(command))
        self.assertEqual(scheduler.list_reminders(), ())
