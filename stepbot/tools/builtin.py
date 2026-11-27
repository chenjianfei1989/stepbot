"""实现计算器、日期时间和等待工具。"""

import re
from datetime import datetime
from decimal import Decimal, localcontext
from operator import add, mul, sub, truediv

from .types import Tool, ToolContext, ToolError


OPERATIONS = {"add": add, "subtract": sub, "multiply": mul, "divide": truediv}


def _decimal(value: object) -> Decimal:
    """只接受有限长度的十进制数字字符串。"""
    if (
        not isinstance(value, str)
        or len(value) > 64
        or re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", value) is None
    ):
        raise ToolError("操作数必须是最多 64 个字符的十进制数字字符串。")
    return Decimal(value)


def _calculate(arguments: dict[str, object], _context: ToolContext) -> str:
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


def _current_datetime(arguments: dict[str, object], _context: ToolContext) -> str:
    """读取运行机器的当前日期时间和时区偏移。"""
    if arguments:
        raise ToolError("日期时间工具不接受参数。")
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _wait_seconds(
    arguments: dict[str, object], context: ToolContext, *, maximum: int
) -> str:
    """检查等待秒数，合法时调用本轮提供的等待函数。"""
    seconds = arguments.get("seconds")
    if arguments.keys() != {"seconds"} or type(seconds) is not int or not 1 <= seconds <= maximum:
        raise ToolError(f"等待时长必须是 1 到 {maximum} 之间的整数秒。")
    context.wait(seconds)
    return f"已等待 {seconds} 秒。"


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
