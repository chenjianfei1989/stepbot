"""处理终端中的一次性和重复定时任务命令。"""

import re

from ..session import SessionError
from ..tool_safety import terminal_text
from .recurrence import RecurringReminder
from .recurring import RecurringScheduler
from .scheduler import ScheduledReminder, Scheduler


_USAGE = (
    '用法：/schedule add 秒数 内容、/schedule every 秒数 内容、/schedule cron "五字段表达式" 内容\n'
    "查询与取消：/schedule list、/schedule show ID、/schedule cancel ID"
)
_STATES = {"pending": "等待中", "completed": "已完成", "cancelled": "已取消"}


def parse_schedule_command(command: str) -> list[str] | None:
    """识别 /schedule 并保留提醒内容里的空格。"""
    words = command.split(maxsplit=3)
    if words and words[0] == "/schedule":
        return words[1:]
    return None


def _number(value: str) -> int:
    """将提醒编号或间隔秒数解析为整数。"""
    if not value.isascii() or not value.isdecimal() or len(value) > 18:
        raise SessionError(_USAGE)
    return int(value)


def _describe(reminder: ScheduledReminder) -> str:
    """把一次性提醒的编号、状态和本地计划时间格式化成一行。"""
    due = reminder.due_at.astimezone().isoformat(timespec="seconds")
    return f"#{reminder.id} {_STATES[reminder.state]} · 计划 {due} · {terminal_text(reminder.message)}"


def _describe_recurring(reminder: RecurringReminder) -> str:
    """把重复规则、下一次时间和触发次数格式化成一行。"""
    plan = f"每 {reminder.expression} 秒" if reminder.kind == "interval" else f"cron {reminder.expression}（UTC）"
    if reminder.cancelled:
        schedule = "已取消"
    else:
        next_at = reminder.next_at.astimezone().isoformat(timespec="seconds")
        schedule = f"下次 {next_at}"
    return f"R{reminder.id} · {plan} · {schedule} · 已执行 {reminder.run_count} 次 · {terminal_text(reminder.message)}"


def manage_schedule(scheduler: Scheduler, args: list[str], recurring: RecurringScheduler | None = None) -> str:
    """创建、查看或取消提醒，返回终端要显示的内容。"""
    if not args:
        return _USAGE
    if args == ["list"]:
        lines = [_describe(reminder) for reminder in scheduler.list_reminders()]
        if recurring is not None:
            lines.extend(_describe_recurring(reminder) for reminder in recurring.store.list_reminders())
        return "\n".join(lines) or "暂无定时任务。"
    if recurring is not None and (args[0] in ("every", "cron") or len(args) == 2 and args[1].startswith("R")):
        return _manage_recurring(recurring, args)
    if len(args) == 3 and args[0] == "add":
        reminder = scheduler.add(_number(args[1]), args[2])
        return f"已创建定时任务 {_describe(reminder)}"
    if len(args) == 2 and args[0] == "cancel":
        identifier = _number(args[1])
        scheduler.cancel(identifier)
        return f"已取消定时任务 #{identifier}。"
    if len(args) == 2 and args[0] == "show":
        reminder = scheduler.get(_number(args[1]))
        details = _describe(reminder)
        if reminder.finished_at is not None:
            finished = reminder.finished_at.astimezone().isoformat(timespec="seconds")
            details += f"\n完成时间：{finished}\n执行结果：{terminal_text(reminder.message)}"
        return details
    raise SessionError(_USAGE)


def _manage_recurring(recurring: RecurringScheduler, args: list[str]) -> str:
    """解释重复命令，用 R 前缀区分数据库和进程内的任务。"""
    if len(args) == 3 and args[0] == "every":
        reminder = recurring.add("interval", str(_number(args[1])), args[2])
        return f"已创建重复计划 {_describe_recurring(reminder)}"
    if args[0] == "cron":
        match = re.fullmatch(r'"([^"]+)"\s+(.+)', " ".join(args[1:]), flags=re.DOTALL)
        if match is None:
            raise SessionError(_USAGE)
        expression = " ".join(match[1].split())
        reminder = recurring.add("cron", expression, match[2])
        return f"已创建重复计划 {_describe_recurring(reminder)}"
    if len(args) == 2 and args[0] == "cancel":
        identifier = _number(args[1][1:])
        recurring.cancel(identifier)
        return f"已取消重复计划 R{identifier}。"
    if len(args) == 2 and args[0] == "show":
        reminder = recurring.store.get(_number(args[1][1:]))
        details = _describe_recurring(reminder)
        if reminder.finished_at is not None:
            finished = reminder.finished_at.astimezone().isoformat(timespec="seconds")
            details += f"\n上次完成时间：{finished}\n上次执行结果：{terminal_text(reminder.message)}"
        return details
    raise SessionError(_USAGE)
