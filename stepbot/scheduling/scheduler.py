"""在后台到点完成一次性本地提醒。"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from threading import Condition, Thread
from time import monotonic
from typing import Literal

from ..session import SessionError


MAX_DELAY_SECONDS = 365 * 24 * 60 * 60


@dataclass(frozen=True)
class ScheduledReminder:
    """记录一次提醒的计划时间、状态和完成时间。"""

    id: int
    message: str
    due_at: datetime
    deadline: float
    state: Literal["pending", "completed", "cancelled"] = "pending"
    finished_at: datetime | None = None


class Scheduler:
    """用一个工作线程处理本次运行中的提醒。"""

    def __init__(self) -> None:
        """初始化进程内的提醒表和工作线程使用的条件变量。"""
        self._changed = Condition()
        self._reminders: dict[int, ScheduledReminder] = {}
        self._running = False

    @contextmanager
    def running(self) -> Iterator[None]:
        """打开调度线程，退出时唤醒它并等待结束。"""
        worker = Thread(target=self._work, name="stepbot-scheduler", daemon=True)
        with self._changed:
            if self._running:
                raise RuntimeError("定时任务调度已经启动。")
            worker.start()
            self._running = True
        try:
            yield
        finally:
            with self._changed:
                self._running = False
                self._changed.notify()
            worker.join()

    def add(self, seconds: int, message: str) -> ScheduledReminder:
        """安排一条提醒，并通知调度线程重新检查最早到期时间。"""
        if not 1 <= seconds <= MAX_DELAY_SECONDS or not message.strip():
            raise SessionError(f"请输入 1 到 {MAX_DELAY_SECONDS} 秒之间的延迟和提醒内容。")
        with self._changed:
            identifier = len(self._reminders) + 1
            now = datetime.now(timezone.utc)
            reminder = ScheduledReminder(
                identifier, message.strip(), now + timedelta(seconds=seconds), monotonic() + seconds,
            )
            self._reminders[identifier] = reminder
            self._changed.notify()
            return reminder

    def list_reminders(self) -> tuple[ScheduledReminder, ...]:
        """返回提醒状态快照，供终端展示。"""
        with self._changed:
            return tuple(self._reminders.values())

    def _get_reminder(self, identifier: int) -> ScheduledReminder:
        """按编号返回提醒，找不到时给出可显示的错误。"""
        reminder = self._reminders.get(identifier)
        if reminder is None:
            raise SessionError(f"找不到定时任务 #{identifier}。")
        return reminder

    def get(self, identifier: int) -> ScheduledReminder:
        """查询指定提醒。"""
        with self._changed:
            return self._get_reminder(identifier)

    def cancel(self, identifier: int) -> None:
        """取消尚未完成的提醒，与调度线程共用同一把锁。"""
        with self._changed:
            reminder = self._get_reminder(identifier)
            if reminder.state != "pending":
                raise SessionError(f"定时任务 #{identifier} 已经结束。")
            self._reminders[identifier] = replace(reminder, state="cancelled")
            self._changed.notify()

    def _work(self) -> None:
        """用单调时钟计算剩余时间，到期后记录结果。"""
        with self._changed:
            while self._running:
                pending = (reminder for reminder in self._reminders.values() if reminder.state == "pending")
                next_reminder = min(pending, key=lambda reminder: reminder.deadline, default=None)
                if next_reminder is None:
                    self._changed.wait()
                    continue
                remaining = next_reminder.deadline - monotonic()
                if remaining > 0:
                    self._changed.wait(remaining)
                    continue
                self._reminders[next_reminder.id] = replace(
                    next_reminder, state="completed", finished_at=datetime.now(timezone.utc),
                )
