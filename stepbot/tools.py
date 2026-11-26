"""注册内置工具，并校验模型提出的工具调用。"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, localcontext
from functools import partial
from operator import add, mul, sub, truediv
from time import sleep

from .config import (
    CALCULATOR_SETTING,
    DATETIME_SETTING,
    TOOL_DEFAULTS,
    WAIT_MAX_SETTING,
    WAIT_SETTING,
    parse_tool_enabled,
    parse_wait_limit,
    read_settings,
)
from .model import ToolCall

OPERATIONS = {"add": add, "subtract": sub, "multiply": mul, "divide": truediv}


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


@dataclass(frozen=True)
class Tool:
    """工具公开的名称、参数定义和本地处理函数。"""

    name: str
    description: str
    properties: dict[str, object]
    handler: Callable[[dict[str, object], Callable[[int], None]], str]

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
                    "required": list(self.properties),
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
            for name, tool in ((CALCULATOR_SETTING, CALCULATOR), (DATETIME_SETTING, CURRENT_DATETIME))
            if parse_tool_enabled(name, settings[name])
        ]
        maximum = parse_wait_limit(settings[WAIT_MAX_SETTING])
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
