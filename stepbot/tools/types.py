"""定义所有工具共用的参数、预览、回调和模型接口。"""

from collections.abc import Callable
from dataclasses import dataclass

from ..tool_safety import terminal_text


APPROVAL_REQUIRED = "此操作需要在普通命令行或终端界面确认。"


class ToolError(Exception):
    """向模型返回的工具名称、参数或运算错误。"""


@dataclass(frozen=True)
class ToolProposal:
    """需要用户确认的工具操作及其预览。"""

    action: str
    preview_text: str

    def preview(self) -> str:
        """将操作名称和预览正文转成终端可安全显示的文字。"""
        return terminal_text(f"{self.action}\n{self.preview_text}")


@dataclass(frozen=True)
class ToolContext:
    """提供等待、确认、中止检查和本轮调用额度。"""

    wait: Callable[[int], None]
    approve_tool: Callable[[ToolProposal], bool] | None
    check_cancelled: Callable[[], None] | None = None
    reserve_calls: Callable[[int], bool] | None = None
    report_progress: Callable[[str], None] | None = None


@dataclass(frozen=True)
class Tool:
    """保存模型能看到的名称和参数说明，以及实际执行操作的 Python 函数。"""

    name: str
    description: str
    properties: dict[str, object]
    handler: Callable[[dict[str, object], ToolContext], str]
    optional_parameters: tuple[str, ...] = ()
    max_argument_chars: int = 512
    previews_before_execution: bool = False
    external_output: bool = False
    input_schema: dict[str, object] | None = None

    def definition(self) -> dict[str, object]:
        """生成发给 Chat Completions 的工具定义。"""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.input_schema if self.input_schema is not None else {
                    "type": "object",
                    "properties": self.properties,
                    "required": [name for name in self.properties if name not in self.optional_parameters],
                    "additionalProperties": False,
                },
            },
        }


def _confirm_tool(context: ToolContext, proposal: ToolProposal) -> None:
    """把操作预览交给终端审批，无法确认或用户拒绝时报告工具错误。"""
    if context.approve_tool is None:
        raise ToolError(APPROVAL_REQUIRED)
    if not context.approve_tool(proposal):
        raise ToolError("用户已拒绝此操作。")
