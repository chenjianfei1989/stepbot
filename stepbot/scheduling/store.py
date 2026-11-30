"""用 MySQL 保存工作区的重复提醒和执行进度。"""

import os
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

from mysql.connector.abstracts import MySQLCursorAbstract

from ..session import SessionError
from .recurrence import RecurrenceKind, RecurringReminder


_FIELDS = "id, kind, expression, message, next_at, run_count, finished_at, cancelled"


def _reminder(row: tuple) -> RecurringReminder:
    """把数据库的 UTC 时间还原成带时区的 datetime。"""
    identifier, kind, expression, message, due, count, finished, cancelled = row
    return RecurringReminder(
        identifier, kind, expression, message, due.replace(tzinfo=timezone.utc), count,
        finished.replace(tzinfo=timezone.utc) if finished is not None else None, bool(cancelled),
    )


class RecurringStore:
    """使用与文档索引和关系图谱一致的工作区隔离方式。"""

    def __init__(self, open_cursor: Callable[[], AbstractContextManager[MySQLCursorAbstract]], workspace: Path) -> None:
        """绑定数据库游标工厂与工作区，并创建重复提醒表。"""
        self._cursor = open_cursor
        self._workspace = sha256(os.path.normcase(str(workspace.resolve())).encode("utf-8")).digest()
        with self._cursor() as cursor:
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS stepbot_recurring_schedules (
                    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY COMMENT '重复提醒的数字 ID',
                    workspace_key BINARY(32) NOT NULL COMMENT '工作区路径摘要',
                    kind VARCHAR(8) NOT NULL COMMENT '重复方式，interval 为固定间隔，cron 为日历规则',
                    expression VARCHAR(255) NOT NULL COMMENT '间隔秒数或五字段 UTC cron 表达式',
                    message TEXT NOT NULL COMMENT '到期时保留供查询的提醒正文',
                    next_at DATETIME(6) NOT NULL COMMENT '下次触发时间，统一使用 UTC',
                    run_count BIGINT UNSIGNED NOT NULL DEFAULT 0 COMMENT '累计记录的触发次数',
                    finished_at DATETIME(6) NULL COMMENT '最近一次触发时间，使用 UTC',
                    cancelled TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否已取消，1 表示取消',
                    KEY idx_stepbot_recurring_due (workspace_key, cancelled, next_at)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='StepBot 工作区重复定时提醒'
                """
            )

    def add(self, kind: RecurrenceKind, expression: str, message: str, due: datetime) -> RecurringReminder:
        """保存重复规则和首次触发时间，返回带编号的计划。"""
        with self._cursor() as cursor:
            cursor.execute(
                "INSERT INTO stepbot_recurring_schedules (workspace_key, kind, expression, message, next_at) "
                "VALUES (%s, %s, %s, %s, %s)",
                (self._workspace, kind, expression, message, due.replace(tzinfo=None)),
            )
            return RecurringReminder(cursor.lastrowid, kind, expression, message, due)

    def list_reminders(self) -> tuple[RecurringReminder, ...]:
        """按编号列出当前工作区的重复提醒。"""
        with self._cursor() as cursor:
            cursor.execute(
                f"SELECT {_FIELDS} FROM stepbot_recurring_schedules WHERE workspace_key = %s ORDER BY id",
                (self._workspace,),
            )
            return tuple(_reminder(row) for row in cursor)

    def get(self, identifier: int) -> RecurringReminder:
        """按编号读取当前工作区的一条重复提醒。"""
        with self._cursor() as cursor:
            cursor.execute(
                f"SELECT {_FIELDS} FROM stepbot_recurring_schedules WHERE workspace_key = %s AND id = %s",
                (self._workspace, identifier),
            )
            row = cursor.fetchone()
            if row is None:
                raise SessionError(f"找不到重复计划 R{identifier}。")
            return _reminder(row)

    def earliest(self) -> RecurringReminder | None:
        """查询还没有取消且下一次触发时间最早的计划。"""
        with self._cursor() as cursor:
            cursor.execute(
                f"SELECT {_FIELDS} FROM stepbot_recurring_schedules WHERE workspace_key = %s AND cancelled = 0 "
                "ORDER BY next_at, id LIMIT 1", (self._workspace,),
            )
            row = cursor.fetchone()
            return _reminder(row) if row is not None else None

    def cancel(self, identifier: int) -> bool:
        """取消当前工作区中仍有效的指定重复提醒。"""
        with self._cursor() as cursor:
            cursor.execute(
                "UPDATE stepbot_recurring_schedules SET cancelled = 1 WHERE workspace_key = %s AND id = %s "
                "AND cancelled = 0", (self._workspace, identifier),
            )
            return cursor.rowcount == 1

    def record_run(self, reminder: RecurringReminder, now: datetime, following: datetime) -> bool:
        """只有仍处于同一次计划时才更新，多个进程也只记录一次。"""
        with self._cursor() as cursor:
            cursor.execute(
                "UPDATE stepbot_recurring_schedules SET next_at = %s, finished_at = %s, run_count = run_count + 1 "
                "WHERE workspace_key = %s AND id = %s AND cancelled = 0 AND next_at = %s",
                (following.replace(tzinfo=None), now.replace(tzinfo=None), self._workspace,
                 reminder.id, reminder.next_at.replace(tzinfo=None)),
            )
            return cursor.rowcount == 1
