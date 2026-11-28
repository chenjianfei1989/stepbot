"""管理普通对话和常驻模式共用的后台线程。"""

from collections.abc import Iterator
from contextlib import contextmanager

from ..scheduling.recurring import RecurringScheduler
from ..tasks.worker import TaskQueue


@contextmanager
def run_background_jobs(recurring: RecurringScheduler, tasks: TaskQueue) -> Iterator[None]:
    """先通知两个线程停下，再等待已开始的工作结束。"""
    with recurring.running(), tasks.running():
        try:
            yield
        finally:
            tasks.request_stop()
            recurring.request_stop()
