"""在 StepBot 运行期间触发已保存在 MySQL 的重复提醒。"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from threading import Event, Thread

from ..session import SessionError
from .recurrence import RecurrenceKind, RecurringReminder, next_time
from .scheduler import MAX_DELAY_SECONDS
from .store import RecurringStore


_REFRESH_SECONDS = 5


class RecurringScheduler:
    """负责重复提醒的创建、唤醒和后台执行。"""

    def __init__(self, store: RecurringStore) -> None:
        """保存重复计划的存储对象，并创建线程停止与唤醒信号。"""
        self.store = store
        self._wake = Event()
        self._stop = Event()

    @contextmanager
    def running(self) -> Iterator[None]:
        """开启后台线程，退出时唤醒并等待它结束。"""
        self._stop.clear()
        worker = Thread(target=self._work, name="stepbot-recurring", daemon=True)
        worker.start()
        try:
            yield
        finally:
            self.request_stop()
            worker.join()

    def request_stop(self) -> None:
        """停止检查新提醒并唤醒等待中的线程。"""
        self._stop.set()
        self._wake.set()

    def add(self, kind: RecurrenceKind, expression: str, message: str) -> RecurringReminder:
        """校验重复计划并算出首次触发时间，写库后唤醒线程。"""
        if not message.strip():
            raise SessionError("请输入重复提醒的内容。")
        if kind == "interval" and not 1 <= int(expression) <= MAX_DELAY_SECONDS:
            raise SessionError(f"固定间隔应为 1 到 {MAX_DELAY_SECONDS} 秒。")
        due = next_time(kind, expression, datetime.now(timezone.utc))
        reminder = self.store.add(kind, expression, message.strip(), due)
        self._wake.set()
        return reminder

    def cancel(self, identifier: int) -> None:
        """将指定重复计划标记为取消，并唤醒调度线程。"""
        if not self.store.cancel(identifier):
            raise SessionError(f"重复计划 R{identifier} 不存在或已经取消。")
        self._wake.set()

    def _work(self) -> None:
        """查找最早的未取消计划，到期后记录本次触发并推进到下一次。"""
        while True:
            self._wake.clear()
            if self._stop.is_set():
                return
            try:
                reminder = self.store.earliest()
                if self._stop.is_set():
                    return
                now = datetime.now(timezone.utc)
                if reminder is not None:
                    remaining = (reminder.next_at - now).total_seconds()
                    if remaining <= 0:
                        following = next_time(reminder.kind, reminder.expression, now, previous=reminder.next_at)
                        self.store.record_run(reminder, now, following)
                        continue
                    self._wake.wait(min(remaining, _REFRESH_SECONDS))
                    continue
            except SessionError:
                # 数据库暂时不可用时，保留原计划，稍后重试。
                pass
            self._wake.wait(_REFRESH_SECONDS)
