"""读取一轮模型回复，执行工具，并将结果交回模型。"""

import json
from collections.abc import Callable
from time import sleep

from ..extensions.events import ExtensionEvent
from ..model import ModelClient, ModelError, ModelMessage, ToolCall, read_model_reply
from ..tool_safety import EXTERNAL_CONTENT_GUIDANCE, find_suspicious_instructions
from ..tools import ToolActivity, ToolRegistry, ToolProposal
from .turn import TurnCancelled, TurnControl


MAX_TOOL_CALLS = 5


def generate_reply(
    model: ModelClient,
    tools: ToolRegistry,
    messages: list[ModelMessage],
    *,
    session_id: str,
    control: TurnControl | None = None,
    on_chunk: Callable[[str], None] | None = None,
    on_tool: Callable[[ToolActivity], None] | None = None,
    approve_tool: Callable[[ToolProposal], bool] | None = None,
    external_warning: bool = False,
) -> str:
    """用当前请求的消息完成工具循环，返回这一轮的完整回复。"""
    definitions = tools.definitions()
    check_cancelled = control.check if control is not None else None
    wait = control.wait if control is not None else sleep
    replies: list[str] = []
    tool_count = 0

    def reserve_calls(count: int) -> bool:
        """让普通调用、脚本子步骤和委派中的工具共用本轮额度。"""
        nonlocal tool_count
        if tool_count + count > MAX_TOOL_CALLS:
            return False
        tool_count += count
        return True

    try:
        while True:
            # definitions 是可用工具列表。这里判断本轮是否还剩调用次数。
            has_tool_calls_remaining = tool_count < MAX_TOOL_CALLS
            text, calls = read_model_reply(
                model, messages, tools=definitions, allow_tools=has_tool_calls_remaining,
                on_chunk=on_chunk, check_cancelled=check_cancelled,
            )
            replies.append(text)
            if not calls:
                if not text.strip():
                    if tool_count:
                        raise ModelError("模型服务没有根据工具结果返回文本回复。")
                    raise ModelError("模型服务没有返回文本回复。")
                return "".join(replies)
            if not definitions:
                raise ModelError("模型请求了工具调用，但当前未启用工具。")
            if not has_tool_calls_remaining:
                raise ModelError(f"本轮已达到 {MAX_TOOL_CALLS} 次工具调用上限。")

            messages.append({"role": "assistant", "content": text or None, "tool_calls": calls})
            for call in calls:
                if check_cancelled is not None:
                    check_cancelled()
                if reserve_calls(1):
                    result = tools.run(
                        call, wait=wait, approve_tool=approve_tool,
                        check_cancelled=check_cancelled, reserve_calls=reserve_calls,
                        external_warning=external_warning, on_activity=on_tool,
                    )
                else:
                    result = {"error": f"本轮已达到 {MAX_TOOL_CALLS} 次工具调用上限，该请求未执行。"}
                tools.emit_extension_event(ExtensionEvent(
                    "tool_finished", session_id, tool_name=call["function"]["name"], success="error" not in result,
                ))
                if check_cancelled is not None:
                    check_cancelled()
                found_warning = _append_tool_result(tools, messages, call, result, on_tool)
                external_warning = external_warning or found_warning
    except KeyboardInterrupt:
        raise TurnCancelled from None


def _append_tool_result(
    tools: ToolRegistry,
    messages: list[ModelMessage],
    call: ToolCall,
    result: dict[str, str],
    on_tool: Callable[[ToolActivity], None] | None,
) -> bool:
    """标记来源、通知终端并追加工具消息，返回本次是否发现可疑内容。"""
    tool_name = call["function"]["name"]
    payload: dict[str, object] = dict(result)
    warnings: tuple[str, ...] = ()
    if "result" in result and tools.has_external_output(tool_name):
        warnings = find_suspicious_instructions(result["result"])
        payload["external_content"] = {
            "source": tool_name, "trusted": False, "warnings": warnings,
        }
        if messages[0]["role"] != "system":
            # 来源说明由程序添加，外部文本始终保留在工具消息里。
            messages.insert(0, {"role": "system", "content": EXTERNAL_CONTENT_GUIDANCE})
    if on_tool is not None:
        on_tool(ToolActivity(tool_name, result, warnings))
    messages.append({
        "role": "tool",
        "tool_call_id": call["id"],
        "content": json.dumps(payload, ensure_ascii=False),
    })
    return bool(warnings)
