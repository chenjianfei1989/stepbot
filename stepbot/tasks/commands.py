"""解析终端的后台任务命令并格式化查询结果。"""

import re

from ..session import SessionError
from ..tool_safety import terminal_text
from .store import Task
from .worker import TaskQueue


_USAGE = (
    "用法：/tasks submit 问题、/tasks list、/tasks show T编号、"
    "/tasks append T编号 补充说明、/tasks cancel T编号"
)
_STATUS = {
    "queued": ("排队中", "等待领取"),
    "running": ("运行中", "等待模型回复"),
    "completed": ("已完成", "回复已保存"),
    "failed": ("失败", "失败原因已保存"),
    "cancelled": ("已取消", "任务已停止接收结果"),
}


def parse_tasks_command(command: str) -> list[str] | None:
    """拆分任务命令、编号和正文，保留正文里的内部空格。"""
    parts = command.split(maxsplit=2)
    if not parts or parts[0] != "/tasks":
        return None
    if len(parts) == 3 and parts[1] == "append":
        return ["append", *parts[2].split(maxsplit=1)]
    return parts[1:]


def manage_tasks(queue: TaskQueue, args: list[str]) -> str:
    """执行后台任务的提交、查询、追加或取消，并生成终端反馈。"""
    if not args:
        return _USAGE
    action, *arguments = args
    if action == "list" and not arguments:
        lines = [_describe(task, " ".join(task.prompt.split())) for task in queue.store.recent()]
        dispatch_error = queue.dispatch_error
        if dispatch_error:
            lines.insert(0, f"最近一次派发失败：{terminal_text(dispatch_error)}")
        return "\n".join(lines) if lines else "当前工作区没有后台任务。"
    if action == "submit" and len(arguments) == 1:
        identifier = queue.submit(arguments[0].strip())
        return f"已提交后台任务 T{identifier}。用 /tasks show T{identifier} 查看进度。"
    if action == "show" and len(arguments) == 1:
        task = queue.store.get(_parse_id(arguments[0]))
        details = _describe(task, task.prompt)
        if task.outcome is not None:
            label = "回复" if task.state == "completed" else "失败原因"
            details += f"\n{label}：\n{terminal_text(task.outcome)}"
        return details
    if action == "append" and len(arguments) == 2:
        identifier = _parse_id(arguments[0])
        queue.append(identifier, arguments[1])
        return f"已给后台任务 T{identifier} 追加说明，并重新排队。"
    if action == "cancel" and len(arguments) == 1:
        identifier = _parse_id(arguments[0])
        queue.cancel(identifier)
        return f"已取消后台任务 T{identifier}。"
    raise SessionError(_USAGE)


def _parse_id(value: str) -> int:
    """解析带 T 前缀的任务编号，并检查是否在数据库整数范围内。"""
    match = re.fullmatch(r"T([1-9][0-9]{0,19})", value)
    if match is not None:
        identifier = int(match[1])
        if identifier <= 2**64 - 1:
            return identifier
    raise SessionError("请输入有效的任务 ID，例如 T1。")


def _describe(task: Task, prompt: str) -> str:
    """把任务编号、状态、进度和正文格式化成终端文字。"""
    status, progress = _STATUS[task.state]
    if task.state == "running" and task.receiving:
        progress = "正在接收模型回复"
    return f"T{task.id} {status} · {progress} · 配置 {task.profile}\n问题：{terminal_text(prompt)}"
