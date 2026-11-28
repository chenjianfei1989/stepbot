"""定义重复提醒和下一次执行时间的计算规则。"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from croniter import croniter

from ..session import SessionError


RecurrenceKind = Literal["interval", "cron"]


@dataclass(frozen=True)
class RecurringReminder:
    """保存重复计划、下一次时间和最近一次完成结果。"""

    id: int
    kind: RecurrenceKind
    expression: str
    message: str
    next_at: datetime
    run_count: int = 0
    finished_at: datetime | None = None
    cancelled: bool = False


def next_time(kind: RecurrenceKind, expression: str, after: datetime, *, previous: datetime | None = None) -> datetime:
    """计算严格晚于 after 的触发时间。间隔计划保持原有节拍。"""
    if kind == "interval":
        step = timedelta(seconds=int(expression))
        if previous is None:
            return after + step
        return previous + step * ((after - previous) // step + 1)
    try:
        if len(expression) > 255 or len(expression.split()) != 5:
            raise ValueError
        return croniter(expression, after).get_next(datetime)
    except ValueError:
        raise SessionError("请输入可以计算下一次时间的五字段 UTC cron 表达式。") from None
