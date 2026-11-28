"""提供按空白统计词数与字符数的演示工具。"""

import json

from stepbot.tools import Tool, ToolContext, ToolError


def _count(arguments: dict[str, object], _context: ToolContext) -> str:
    """返回原文字符数和按空白分隔的词数。"""
    text = arguments.get("text")
    if arguments.keys() != {"text"} or not isinstance(text, str):
        raise ToolError("请提供字符串参数 text。")
    return json.dumps({"characters": len(text), "words": len(text.split())})


def register_tools() -> tuple[Tool, ...]:
    """向 StepBot 提供本扩展的工具定义。"""
    return (Tool(
        name="count",
        description="统计文本的字符数和按空白分隔的词数。",
        properties={"text": {"type": "string", "description": "要统计的原文"}},
        handler=_count,
    ),)
