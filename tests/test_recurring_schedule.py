"""验证固定间隔、cron 计算和从持久化计划恢复。"""

import sqlite3
import unittest
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest.mock import patch

from stepbot.scheduling.commands import manage_schedule, parse_schedule_command
from stepbot.scheduling.recurrence import next_time
from stepbot.scheduling.recurring import RecurringScheduler
from stepbot.scheduling.scheduler import Scheduler
from stepbot.scheduling.store import RecurringStore
from stepbot.session import SessionError


class RecurringScheduleTests(unittest.TestCase):
    @contextmanager
    def open_cursor(self):
        """在测试中用 SQLite 文件模拟持久化游标，保留更新条件。"""
        with closing(sqlite3.connect(self.database)) as connection, connection:
            with closing(connection.cursor()) as cursor:
                class Cursor:
                    def execute(self, sql, parameters=()):
                        """将重复计划存储的 SQL 和时间参数适配成 SQLite 可执行的形式。"""
                        if sql.lstrip().startswith("CREATE TABLE"):
                            sql = (
                                "CREATE TABLE IF NOT EXISTS stepbot_recurring_schedules ("
                                "id INTEGER PRIMARY KEY AUTOINCREMENT, workspace_key BLOB, kind TEXT, expression TEXT, "
                                "message TEXT, next_at TEXT, run_count INTEGER DEFAULT 0, finished_at TEXT, "
                                "cancelled INTEGER DEFAULT 0)"
                            )
                        values = tuple(value.isoformat() if isinstance(value, datetime) else value for value in parameters)
                        cursor.execute(sql.replace("%s", "?"), values)

                    @property
                    def lastrowid(self):
                        """返回测试数据库为新计划分配的编号。"""
                        return cursor.lastrowid

                    @property
                    def rowcount(self):
                        """返回上一条更新修改的记录数。"""
                        return cursor.rowcount

                    def fetchone(self):
                        """读取一条计划记录，并把存储的时间文本恢复成日期时间。"""
                        row = cursor.fetchone()
                        if row is None:
                            return None
                        identifier, kind, expression, message, due, count, finished, cancelled = row
                        return (
                            identifier, kind, expression, message, datetime.fromisoformat(due), count,
                            datetime.fromisoformat(finished) if finished else None, cancelled,
                        )

                yield Cursor()

    def test_recurring_plans_are_restored_and_missed_runs_are_coalesced(self) -> None:
        """验证重启后仍能读取重复计划，并把停运期间错过的触发合并补记。"""
        workspace = Path(self.enterContext(TemporaryDirectory()))
        self.database = workspace / "test.sqlite"
        initial = datetime(2026, 1, 1, 1, 0, 4, tzinfo=timezone.utc)
        reboot = datetime(2026, 1, 1, 1, 5, 21, tzinfo=timezone.utc)
        first_store = RecurringStore(self.open_cursor, workspace)
        first = RecurringScheduler(first_store)
        with patch("stepbot.scheduling.recurring.datetime") as clock:
            clock.now.return_value = initial
            interval = manage_schedule(Scheduler(), parse_schedule_command("/schedule every 10 间隔提醒"), first)
            cron = manage_schedule(Scheduler(), parse_schedule_command('/schedule cron "* * * * *" 整分钟 提醒'), first)
            self.assertIn("R1", interval)
            self.assertIn("R2", cron)

            store = RecurringStore(self.open_cursor, workspace)
            self.assertEqual(store.get(2).message, "整分钟 提醒")
            self.assertIsNone(RecurringStore(self.open_cursor, workspace / "other").earliest())
            clock.now.return_value = reboot
            stale = store.get(1)
            restored = RecurringScheduler(store)
            with restored.running():
                deadline = monotonic() + 4
                while store.get(2).run_count == 0 and monotonic() < deadline:
                    sleep(0.02)
                self.assertEqual(store.get(1).run_count, 1)
                self.assertEqual(store.get(2).run_count, 1)
                self.assertEqual(store.get(1).next_at, reboot.replace(second=24))
                self.assertEqual(store.get(2).next_at, reboot.replace(minute=6, second=0))
                self.assertFalse(store.record_run(stale, reboot, store.get(1).next_at))
                self.assertIn("上次执行结果：间隔提醒", manage_schedule(Scheduler(), ["show", "R1"], restored))
                restored.cancel(1)
                self.assertTrue(store.get(1).cancelled)

    def test_cron_uses_five_fields_and_requires_a_future_match(self) -> None:
        """验证 cron 只接受五个字段，并要求能算出未来的触发时间。"""
        now = datetime(2026, 11, 30, 0, 59, 59, tzinfo=timezone.utc)
        self.assertEqual(next_time("cron", "0 1 * * 1-5", now), now.replace(hour=1, minute=0, second=0))
        for invalid in ("* * * * * *", "0 0 31 2 *", "* nope * * *"):
            with self.subTest(invalid=invalid), self.assertRaises(SessionError):
                next_time("cron", invalid, now)
