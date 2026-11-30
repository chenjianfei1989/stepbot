"""将工具活动及外部内容提醒格式化为终端提示。"""

import json
from dataclasses import dataclass

from ..tool_safety import terminal_text
from .files import LIST_FILES, READ_TEXT, SEARCH_TEXT
from .help_tools import READ_DOCS, SEARCH_DOCS
from .web_reader import READ_WEB_PAGE


@dataclass(frozen=True)
class ToolActivity:
    """将一次工具调用的结果或错误格式化成终端提示。"""

    name: str
    outcome: dict[str, str]
    warnings: tuple[str, ...] = ()

    def __str__(self) -> str:
        """生成终端可安全显示的工具提示，必要时附上外部内容提醒。"""
        summary = terminal_text(self._summary())
        if self.warnings:
            return f"外部内容含可疑指令（{'、'.join(self.warnings)}）。\n{summary}"
        return summary

    def _summary(self) -> str:
        """按工具及其结果类型选择适合终端的摘要。"""
        if "progress" in self.outcome:
            return self.outcome["progress"]
        if "error" in self.outcome:
            return f"工具 {self.name} 执行失败：{self.outcome['error']}"
        if self.name in (READ_TEXT.name, READ_DOCS.name):
            return f"工具 {self.name} 已读取文本（{len(self.outcome['result'])} 字符）"
        if self.name == READ_WEB_PAGE.name:
            page = json.loads(self.outcome["result"])
            suffix = "，正文已截断" if page["truncated"] else ""
            return f"工具 {self.name} 已读取网页（{len(page['text'])} 字符{suffix}）"
        if self.name in (LIST_FILES.name, SEARCH_TEXT.name, SEARCH_DOCS.name):
            return f"工具 {self.name} 已完成，返回 {len(json.loads(self.outcome['result'])['matches'])} 条结果"
        if self.name == "delegate_task":
            reply = json.loads(self.outcome["result"])
            return f"专用 Agent {reply['agent']} 已返回结果，供主 Agent 整理。"
        if self.name == "delegate_tasks":
            lines = ["并行委派结果"]
            for task in json.loads(self.outcome["result"])["tasks"]:
                label = f"子任务 {task['id']}（{task['agent']}）"
                if task["status"] == "completed":
                    suffix = "（回复已截断）" if task["truncated"] else ""
                    lines.append(f"{label} 已完成{suffix}\n{task['reply']}")
                else:
                    lines.append(f"{label} 失败\n{task['error']}")
            return "\n".join(lines)
        return f"工具 {self.name} 已执行，结果：{self.outcome['result']}"
