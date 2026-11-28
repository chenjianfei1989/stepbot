"""处理终端中的一次性定时任务命令。"""

from ..session import SessionError
from ..tool_safety import terminal_text
from .scheduler import ScheduledReminder, Scheduler


_USAGE = "用法：/schedule add 秒数 内容、/schedule list、/schedule show ID、/schedule cancel ID"
_STATES = {"pending": "等待中", "completed": "已完成", "cancelled": "已取消"}


def parse_schedule_command(command: str) -> list[str] | None:
    """识别 /schedule 并保留提醒内容里的空格。"""
    words = command.split(maxsplit=3)
    if words and words[0] == "/schedule":
        return words[1:]
    return None


def _number(value: str) -> int:
    if not value.isascii() or not value.isdecimal() or len(value) > 18:
        raise SessionError(_USAGE)
    return int(value)


def _describe(reminder: ScheduledReminder) -> str:
    due = reminder.due_at.astimezone().isoformat(timespec="seconds")
    return f"#{reminder.id} {_STATES[reminder.state]} · 计划 {due} · {terminal_text(reminder.message)}"


def manage_schedule(scheduler: Scheduler, args: list[str]) -> str:
    """创建、查看或取消提醒，返回终端要显示的内容。"""
    if not args:
        return _USAGE
    if args == ["list"]:
        reminders = scheduler.list_reminders()
        return "\n".join(_describe(reminder) for reminder in reminders) or "暂无定时任务。"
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
