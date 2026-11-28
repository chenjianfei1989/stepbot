"""解析终端的后台任务命令并格式化查询结果。"""

import re

from ..session import SessionError
from ..tool_safety import terminal_text
from .store import Task
from .worker import TaskQueue


_USAGE = "用法：/tasks submit 问题、/tasks list、/tasks show T编号"
_STATUS = {
    "queued": ("排队中", "等待领取"),
    "running": ("运行中", "等待模型回复"),
    "completed": ("已完成", "回复已保存"),
    "failed": ("失败", "失败原因已保存"),
}


def parse_tasks_command(command: str) -> list[str] | None:
    parts = command.split(maxsplit=2)
    return parts[1:] if parts and parts[0] == "/tasks" else None


def manage_tasks(queue: TaskQueue, args: list[str]) -> str:
    if not args:
        return _USAGE
    action, *arguments = args
    if action == "list" and not arguments:
        lines = [_describe(task, " ".join(task.prompt.split())) for task in queue.store.recent()]
        return "\n".join(lines) if lines else "当前工作区没有后台任务。"
    if action == "submit" and len(arguments) == 1:
        identifier = queue.submit(arguments[0].strip())
        return f"已提交后台任务 T{identifier}。用 /tasks show T{identifier} 查看进度。"
    if action == "show" and len(arguments) == 1:
        match = re.fullmatch(r"T([1-9][0-9]{0,19})", arguments[0])
        if match is not None and (identifier := int(match[1])) <= 2**64 - 1:
            task = queue.store.get(identifier)
            details = _describe(task, task.prompt)
            if task.outcome is not None:
                label = "回复" if task.state == "completed" else "失败原因"
                details += f"\n{label}：\n{terminal_text(task.outcome)}"
            return details
    raise SessionError(_USAGE)


def _describe(task: Task, prompt: str) -> str:
    status, progress = _STATUS[task.state]
    if task.state == "running" and task.receiving:
        progress = "正在接收模型回复"
    return f"T{task.id} {status} · {progress} · 配置 {task.profile}\n问题：{terminal_text(prompt)}"
