"""校验并执行由工具调用和结果引用组成的 JSON 脚本。"""

import json
import re
from collections.abc import Callable, Collection

MAX_SCRIPT_STEPS = 4
MAX_SCRIPT_ARGUMENT_CHARS = 8 * 1024
MAX_SCRIPT_OUTPUT_BYTES = 64 * 1024


class ToolScriptError(Exception):
    """可以交给调用方显示的脚本错误。"""


def _valid_output_ids(values: object, seen: set[str]) -> bool:
    """检查输出列表只引用脚本中已声明的步骤。"""
    return (
        isinstance(values, list) and bool(values) and len(values) <= len(seen)
        and all(isinstance(value, str) and value in seen for value in values)
        and len(values) == len(set(values))
    )


def run_tool_script(
    arguments: dict[str, object],
    *,
    available_tools: Collection[str],
    run_step: Callable[[str, dict[str, object]], dict[str, str]],
    reserve_calls: Callable[[int], bool] | None = None,
) -> str:
    """校验整个脚本，逐步执行，并只返回 outputs 选中的结果。"""
    steps = arguments.get("steps")
    if arguments.keys() != {"steps", "outputs"} or not isinstance(steps, list) or not 0 < len(steps) <= MAX_SCRIPT_STEPS:
        raise ToolScriptError(f"脚本须提供 1 至 {MAX_SCRIPT_STEPS} 个步骤和 outputs 列表。")

    checked_steps: list[tuple[str, str, dict[str, object]]] = []
    seen: set[str] = set()
    for index, step in enumerate(steps, 1):
        if not isinstance(step, dict) or step.keys() != {"id", "tool", "arguments"}:
            raise ToolScriptError(f"第 {index} 步须提供 id、tool 和 arguments。")
        step_id, tool_name, parameters = step["id"], step["tool"], step["arguments"]
        if not isinstance(step_id, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,31}", step_id) or step_id in seen:
            raise ToolScriptError(f"第 {index} 步的 id 须唯一，以字母开头，最多 32 个字母、数字或下划线。")
        if not isinstance(tool_name, str) or tool_name not in available_tools:
            raise ToolScriptError(f"第 {index} 步指定的工具未启用或不可在脚本中调用。")
        if not isinstance(parameters, dict):
            raise ToolScriptError(f"第 {index} 步的 arguments 须为 JSON 对象。")
        for value in parameters.values():
            if isinstance(value, dict):
                reference = value.get("from")
                if value.keys() != {"from"} or not isinstance(reference, str) or reference not in seen:
                    raise ToolScriptError(f"第 {index} 步的 from 只能引用前面步骤的 id。")
            elif isinstance(value, list):
                raise ToolScriptError(f"第 {index} 步只支持传入单个值或 from 引用。")
        checked_steps.append((step_id, tool_name, parameters))
        seen.add(step_id)

    outputs = arguments["outputs"]
    if not _valid_output_ids(outputs, seen):
        raise ToolScriptError("outputs 须列出至少一个已声明的步骤 id，每个 id 只能列一次。")
    if reserve_calls is not None and not reserve_calls(len(checked_steps)):
        raise ToolScriptError("本轮剩余工具调用次数不足，脚本未开始执行。")

    results: dict[str, str] = {}
    for step_id, tool_name, parameters in checked_steps:
        resolved = {
            name: results[value["from"]] if isinstance(value, dict) else value
            for name, value in parameters.items()
        }
        outcome = run_step(tool_name, resolved)
        if "error" in outcome:
            raise ToolScriptError(f"步骤 {step_id} 失败：{outcome['error']}")
        results[step_id] = outcome["result"]

    selected = json.dumps({"outputs": {step_id: results[step_id] for step_id in outputs}}, ensure_ascii=False)
    if len(selected.encode("utf-8")) > MAX_SCRIPT_OUTPUT_BYTES:
        raise ToolScriptError("脚本选中的结果超过 64 KiB，请减少输出步骤或缩小读取范围。")
    return selected
