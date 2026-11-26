"""注册内置工具，并校验模型提出的工具调用。"""

import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, localcontext
from fnmatch import fnmatch
from functools import partial
from operator import add, mul, sub, truediv
from pathlib import Path
from time import sleep

from .config import (
    CALCULATOR_SETTING,
    DATETIME_SETTING,
    READ_FILE_SETTING,
    SEARCH_FILES_SETTING,
    TOOL_DEFAULTS,
    WAIT_MAX_SETTING,
    WAIT_SETTING,
    parse_tool_enabled,
    parse_wait_limit,
    read_settings,
)
from .model import ToolCall

OPERATIONS = {"add": add, "subtract": sub, "multiply": mul, "divide": truediv}
WORKSPACE_ROOT = Path.cwd().resolve()
MAX_TEXT_BYTES = 64 * 1024
MAX_SCAN_ENTRIES = 2000
MAX_SEARCH_RESULTS = 50


class ToolError(Exception):
    """向模型返回的工具名称、参数或运算错误。"""


@dataclass(frozen=True)
class ToolActivity:
    """终端展示一次工具调用的结果。"""

    name: str
    outcome: dict[str, str]

    def __str__(self) -> str:
        if "error" in self.outcome:
            return f"工具 {self.name} 执行失败：{self.outcome['error']}"
        if self.name == READ_TEXT.name:
            return f"工具 {self.name} 已读取文本（{len(self.outcome['result'])} 字符）"
        if self.name in (LIST_FILES.name, SEARCH_TEXT.name):
            return f"工具 {self.name} 已完成，返回 {len(json.loads(self.outcome['result'])['matches'])} 条结果"
        return f"工具 {self.name} 已执行，结果：{self.outcome['result']}"


def _decimal(value: object) -> Decimal:
    """只接受有限长度的十进制数字字符串。"""
    if (
        not isinstance(value, str)
        or len(value) > 64
        or re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", value) is None
    ):
        raise ToolError("操作数必须是最多 64 个字符的十进制数字字符串。")
    return Decimal(value)


def _calculate(arguments: dict[str, object], _wait: Callable[[int], None]) -> str:
    """执行两个数的加、减、乘或除。"""
    if arguments.keys() != {"operation", "left", "right"}:
        raise ToolError("请提供 operation、left 和 right 三个参数。")
    operation = arguments["operation"]
    if not isinstance(operation, str) or operation not in OPERATIONS:
        raise ToolError("operation 必须是 add、subtract、multiply 或 divide。")
    left = _decimal(arguments["left"])
    right = _decimal(arguments["right"])
    if operation == "divide" and right == 0:
        raise ToolError("除数不能为零。")
    with localcontext() as context:
        context.prec = 128
        result = format(OPERATIONS[operation](left, right), "f")
    return result.rstrip("0").rstrip(".") if "." in result else result


def _current_datetime(arguments: dict[str, object], _wait: Callable[[int], None]) -> str:
    """读取运行机器的当前日期时间和时区偏移。"""
    if arguments:
        raise ToolError("日期时间工具不接受参数。")
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _wait_seconds(
    arguments: dict[str, object], wait: Callable[[int], None], *, maximum: int
) -> str:
    """验证时长，在限额内执行可中止的等待。"""
    seconds = arguments.get("seconds")
    if arguments.keys() != {"seconds"} or type(seconds) is not int or not 1 <= seconds <= maximum:
        raise ToolError(f"等待时长必须是 1 到 {maximum} 之间的整数秒。")
    wait(seconds)
    return f"已等待 {seconds} 秒。"


def _workspace_path(path: object) -> Path:
    """解析相对路径，并拒绝指向工作区外的目标。"""
    if not isinstance(path, str) or not path.strip() or ":" in path or "\x00" in path:
        raise ToolError("请提供相对于 StepBot 启动目录的文件路径，例如 stepbot/chat.py。")
    relative = Path(path.replace("\\", "/"))
    if relative.anchor or ".." in relative.parts or any(Path(part).is_reserved() for part in relative.parts):
        raise ToolError("只允许读取 StepBot 启动目录及其子目录中的文件。")
    try:
        target = (WORKSPACE_ROOT / relative).resolve()
    except (OSError, RuntimeError):
        raise ToolError("无法解析工作区路径。") from None
    if not target.is_relative_to(WORKSPACE_ROOT):
        raise ToolError("只允许读取 StepBot 启动目录及其子目录中的文件。")
    return target


def _read_utf8(target: Path) -> str:
    """读取有大小上限的普通 UTF-8 文件。"""
    try:
        if not target.is_file():
            raise ToolError("在 StepBot 启动目录中找不到该文件，请检查相对路径是否包含所需子目录。")
        with target.open("rb") as stream:
            data = stream.read(MAX_TEXT_BYTES + 1)
    except (OSError, RuntimeError):
        raise ToolError("无法读取工作区文件，请检查路径和权限。") from None
    if len(data) > MAX_TEXT_BYTES:
        raise ToolError("单个文本文件最多支持 64 KiB。")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ToolError("文件必须采用 UTF-8 编码。") from None
    if "\x00" in text:
        raise ToolError("文件必须是普通文本。")
    return text


def _read_text(arguments: dict[str, object], _wait: Callable[[int], None]) -> str:
    """只读取工作区中的普通 UTF-8 文本，支持指定行范围。"""
    if arguments.keys() - {"path", "start_line", "end_line"}:
        raise ToolError("只支持 path、start_line 和 end_line 参数。")
    start = arguments.get("start_line", 1)
    end = arguments.get("end_line")
    if type(start) is not int or start < 1:
        raise ToolError("起始行必须是从 1 开始的整数。")
    if "end_line" in arguments and (type(end) is not int or end < start):
        raise ToolError("结束行必须是大于或等于起始行的整数。")
    text = _read_utf8(_workspace_path(arguments.get("path")))
    if "start_line" not in arguments and "end_line" not in arguments:
        return text
    lines = text.splitlines(keepends=True)
    if start > len(lines):
        raise ToolError("起始行超出文件行数。")
    return "".join(lines[start - 1 : end])


def _find_files(
    arguments: dict[str, object], _wait: Callable[[int], None], *, search_text: bool
) -> str:
    """按文件名列出文件，或搜索文本并返回匹配行号。"""
    allowed = {"directory", "pattern", "query"} if search_text else {"directory", "pattern"}
    if arguments.keys() - allowed:
        raise ToolError("提供了不支持的搜索参数。")
    directory = _workspace_path(arguments.get("directory", "."))
    if not directory.is_dir():
        raise ToolError("在 StepBot 启动目录中找不到该子目录。")
    pattern = arguments.get("pattern", "*")
    if not isinstance(pattern, str) or not pattern.strip() or any(char in pattern for char in "/\\:"):
        raise ToolError("pattern 必须是文件名模式，例如 *.py。请用 directory 指定子目录。")
    query = arguments.get("query", "")
    if not isinstance(query, str) or (search_text and (not query or "\n" in query or "\r" in query)):
        raise ToolError("请输入单行的非空搜索文本。")

    matches: list[dict[str, str | int]] = []
    scanned = 0
    skipped = 0
    truncated = False
    for current, folders, files in os.walk(directory):
        current_path = Path(current)
        folders.sort(key=lambda name: (name.startswith(".") or name == "__pycache__", name))
        scanned += len(folders)
        if scanned >= MAX_SCAN_ENTRIES:
            truncated = True
            break
        folders[:] = [name for name in folders if _is_direct_path(current_path / name)]
        for name in sorted(files):
            if scanned >= MAX_SCAN_ENTRIES or len(matches) >= MAX_SEARCH_RESULTS:
                truncated = True
                break
            scanned += 1
            if not fnmatch(name, pattern):
                continue
            target = current_path / name
            if not _is_direct_path(target) or not target.is_file():
                continue
            relative = target.relative_to(WORKSPACE_ROOT).as_posix()
            if not search_text:
                matches.append({"path": relative})
                continue
            try:
                text = _read_utf8(target)
            except ToolError:
                skipped += 1
                continue
            for number, line in enumerate(text.splitlines(), 1):
                if query in line:
                    if len(matches) >= MAX_SEARCH_RESULTS:
                        truncated = True
                        break
                    matches.append({"path": relative, "line": number})
            if truncated:
                break
        if truncated:
            break
    return json.dumps({"matches": matches, "truncated": truncated, "skipped": skipped}, ensure_ascii=False)


def _is_direct_path(path: Path) -> bool:
    """遍历时跳过符号链接、目录联接及无法解析的路径。"""
    try:
        return path.resolve() == path
    except (OSError, RuntimeError):
        return False


@dataclass(frozen=True)
class Tool:
    """工具公开的名称、参数定义和本地处理函数。"""

    name: str
    description: str
    properties: dict[str, object]
    handler: Callable[[dict[str, object], Callable[[int], None]], str]
    optional_parameters: tuple[str, ...] = ()

    def definition(self) -> dict[str, object]:
        """生成发给 Chat Completions 的工具定义。"""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": self.properties,
                    "required": [name for name in self.properties if name not in self.optional_parameters],
                    "additionalProperties": False,
                },
            },
        }


CALCULATOR = Tool(
    name="calculator",
    description="对两个十进制数执行一次加、减、乘或除。",
    properties={
        "operation": {"type": "string", "enum": list(OPERATIONS)},
        "left": {"type": "string", "description": "左操作数，使用十进制数字字符串。"},
        "right": {"type": "string", "description": "右操作数，使用十进制数字字符串。"},
    },
    handler=_calculate,
)
CURRENT_DATETIME = Tool(
    name="current_datetime",
    description="获取本机当前的日期、时间和时区偏移，不需要参数。",
    properties={},
    handler=_current_datetime,
)
WAIT_TOOL_NAME = "wait"
READ_TEXT = Tool(
    name="read_text_file",
    description=(
        "读取 StepBot 启动目录及其子目录中的 UTF-8 文本。path 使用相对于启动目录的路径，例如 stepbot/chat.py。"
        "可指定从 1 开始且含结束行的行范围。若找不到文件，请告知用户检查相对路径。"
    ),
    properties={
        "path": {"type": "string", "description": "相对于 StepBot 启动目录的文件路径。"},
        "start_line": {"type": "integer", "minimum": 1},
        "end_line": {"type": "integer", "minimum": 1},
    },
    handler=_read_text,
    optional_parameters=("start_line", "end_line"),
)
SEARCH_SCOPE = {
    "directory": {"type": "string", "description": "相对于启动目录的子目录，默认当前目录。"},
    "pattern": {"type": "string", "description": "文件名通配模式，例如 *.py，默认匹配所有文件名。"},
}
LIST_FILES = Tool(
    name="list_files",
    description="递归列出启动目录或指定子目录中的文件，返回相对于启动目录的路径。",
    properties=SEARCH_SCOPE,
    handler=partial(_find_files, search_text=False),
    optional_parameters=("directory", "pattern"),
)
SEARCH_TEXT = Tool(
    name="search_text",
    description="递归搜索 UTF-8 文本中的字面字符串，区分大小写，返回相对路径和匹配的行号。",
    properties={**SEARCH_SCOPE, "query": {"type": "string"}},
    handler=partial(_find_files, search_text=True),
    optional_parameters=("directory", "pattern"),
)


class ToolRegistry:
    """只允许调用当前已注册的内置工具。"""

    def __init__(self, *tools: Tool) -> None:
        self._tools = {tool.name: tool for tool in tools}

    @classmethod
    def from_env(cls) -> "ToolRegistry":
        """按照项目配置注册工具。"""
        settings = read_settings(TOOL_DEFAULTS)
        tools = [
            tool
            for name, tool in (
                (CALCULATOR_SETTING, CALCULATOR),
                (DATETIME_SETTING, CURRENT_DATETIME),
                (READ_FILE_SETTING, READ_TEXT),
            )
            if parse_tool_enabled(name, settings[name])
        ]
        maximum = parse_wait_limit(settings[WAIT_MAX_SETTING])
        if parse_tool_enabled(SEARCH_FILES_SETTING, settings[SEARCH_FILES_SETTING]):
            tools.extend((LIST_FILES, SEARCH_TEXT))
        if parse_tool_enabled(WAIT_SETTING, settings[WAIT_SETTING]):
            tools.append(
                Tool(
                    name=WAIT_TOOL_NAME,
                    description=f"等待指定的整数秒数，单次最多 {maximum} 秒。等待完成后返回。",
                    properties={"seconds": {"type": "integer", "minimum": 1, "maximum": maximum}},
                    handler=partial(_wait_seconds, maximum=maximum),
                )
            )
        return cls(*tools)

    def definitions(self) -> list[dict[str, object]]:
        """返回当前已启用的工具定义。"""
        return [tool.definition() for tool in self._tools.values()]

    @property
    def enabled(self) -> bool:
        """返回本次启动是否注册了内置工具。"""
        return bool(self._tools)

    def status(self) -> str:
        """返回内置工具的启用状态。"""
        labels = (
            (CALCULATOR.name, "计算器"),
            (CURRENT_DATETIME.name, "日期时间"),
            (WAIT_TOOL_NAME, "等待"),
            (READ_TEXT.name, "文本读取"),
            (LIST_FILES.name, "文件搜索"),
        )
        return " · ".join(
            f"{label}：{'已启用' if name in self._tools else '已停用'}" for name, label in labels
        )

    def run(self, call: ToolCall, *, wait: Callable[[int], None] = sleep) -> dict[str, str]:
        """执行已注册工具，返回结果或可交给模型处理的错误。"""
        function = call["function"]
        tool = self._tools.get(function["name"])
        if tool is None:
            return {"error": "该工具未注册或未启用。"}
        raw_arguments = function["arguments"]
        try:
            arguments = json.loads(raw_arguments) if len(raw_arguments) <= 512 else None
            if not isinstance(arguments, dict):
                raise ToolError("工具参数必须是长度不超过 512 字符的 JSON 对象。")
            return {"result": tool.handler(arguments, wait)}
        except (ToolError, json.JSONDecodeError, RecursionError) as error:
            message = str(error) if isinstance(error, ToolError) else "工具参数不是有效的 JSON。"
            return {"error": message}
