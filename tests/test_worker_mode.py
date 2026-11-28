"""验证常驻入口在请求退出后保存当前任务，并关闭服务。"""

import signal
import sys
import unittest
from contextlib import contextmanager, redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

import main
from stepbot.cli import app, worker_mode
from stepbot.scheduling.recurrence import RecurringReminder
from stepbot.scheduling.recurring import RecurringScheduler
from stepbot.tasks.store import ClaimedTask
from stepbot.tasks.worker import TaskQueue


class WorkerModeTests(unittest.TestCase):
    def test_worker_runs_recurring_and_background_tasks_and_drains_on_signal(self):
        events = []
        in_model = Event()
        release = Event()
        reminder_ran = Event()
        store = Mock()
        task = ClaimedTask(1, 1, "生成回复")
        store.claim.side_effect = [task, ClaimedTask(2, 1, "等待下次启动")]
        store.finish.side_effect = lambda *args: events.append("saved") or True
        recurring_store = Mock()
        due = datetime.now(timezone.utc) - timedelta(seconds=1)
        recurring_store.earliest.side_effect = [RecurringReminder(1, "interval", "1", "提醒", due, 0, None, False), None]
        recurring_store.record_run.side_effect = lambda *args: reminder_ran.set()
        recurring = RecurringScheduler(recurring_store)

        class Model:
            def stream_reply(self, *_args, **_kwargs):
                in_model.set()
                if release.wait(5):
                    yield "完整回复"

        model = Model()
        tasks = TaskQueue(store, model, "default")
        original_stop = tasks.request_stop

        def stop():
            original_stop()
            release.set()

        @contextmanager
        def service():
            events.append("started")
            try:
                yield
            finally:
                events.append("stopped")

        def wait_for_work(_interval):
            try:
                self.assertTrue(in_model.wait(5))
                self.assertTrue(reminder_ran.wait(5))
            finally:
                signal.raise_signal(signal.SIGTERM)

        old_handler = signal.getsignal(signal.SIGTERM)
        with (
            patch.object(sys, "argv", ["main.py", "--worker"]),
            patch.object(app, "SessionStore"),
            patch.object(app, "_load_background_jobs", return_value=(recurring, tasks)),
            patch.object(app, "Conversation") as conversation,
            patch.object(app.ModelClient, "from_env", return_value=model),
            patch.object(worker_mode, "load_extensions", return_value=SimpleNamespace(services=(("demo", service),))),
            patch.object(worker_mode, "sleep", side_effect=wait_for_work),
            patch.object(tasks, "request_stop", side_effect=stop),
            redirect_stdout(StringIO()) as output,
        ):
            self.assertEqual(main.main(), 0)

        conversation.assert_not_called()
        self.assertIs(signal.getsignal(signal.SIGTERM), old_handler)
        store.claim.assert_called_once_with("default")
        store.finish.assert_called_once_with(task, "completed", "完整回复")
        self.assertEqual(events, ["started", "saved", "stopped"])
        self.assertIn("常驻进程已停止", output.getvalue())
