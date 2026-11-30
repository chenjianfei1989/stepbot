"""从工作区加载专用 Agent，并把一项委派的结果返回主 Agent。"""

import json
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from ..config import ConfigError, model_config_names
from ..model import ModelClient, ModelError, ModelMessage, read_model_reply
from ..conversation.prompts import build_system_message, load_prompt_pack
from ..tools.builtin import CALCULATOR, CURRENT_DATETIME
from ..tools.types import Tool, ToolContext, ToolError, ToolProposal, _confirm_tool
from .delegation_batch import run_batch

if TYPE_CHECKING:
    from ..tools import ToolRegistry


_SPECIALIST_TOOLS = {CALCULATOR.name, CURRENT_DATETIME.name}
_TASK_LIMIT = 8000
_TOOL_LIMIT = 3
_BATCH_SIZE = 2


@dataclass(frozen=True)
class Specialist:
    name: str
    description: str
    profile: str
    prompt_sections: tuple[str, ...]
    tools: "ToolRegistry"

    def answer(self, task: str, context: ToolContext) -> str:
        """为单次委派建立独立上下文，执行工具并返回最终文本。"""
        model = ModelClient.from_env(self.profile)
        system = build_system_message(self.prompt_sections, preferences=[], using_documents=False, skill=None)
        messages: list[ModelMessage] = [{"role": "user", "content": task}]
        if system is not None:
            messages.insert(0, system)
        definitions = self.tools.definitions()
        remaining = _TOOL_LIMIT
        while True:
            text, calls = read_model_reply(
                model, messages, tools=definitions, allow_tools=bool(remaining),
                check_cancelled=context.check_cancelled,
            )
            if not calls:
                if not text.strip():
                    raise ModelError("专用 Agent 没有返回文本。")
                return text
            if not definitions or len(calls) > remaining:
                raise ModelError("专用 Agent 请求了未启用的工具或超过工具调用上限。")
            if context.reserve_calls is not None and not context.reserve_calls(len(calls)):
                raise ModelError("本轮剩余的工具调用额度不足。")
            remaining -= len(calls)
            messages.append({"role": "assistant", "content": text or None, "tool_calls": calls})
            for call in calls:
                if context.check_cancelled is not None:
                    context.check_cancelled()
                result = self.tools.run(
                    call, wait=context.wait, approve_tool=context.approve_tool,
                    check_cancelled=context.check_cancelled,
                )
                messages.append({
                    "role": "tool", "tool_call_id": call["id"], "content": json.dumps(result, ensure_ascii=False),
                })


def _load_specialists(workspace: Path, tools: "ToolRegistry") -> dict[str, Specialist]:
    """读取 agents.toml，并为每个专用 Agent 选定提示词包和工具。"""
    path = workspace.resolve() / "agents.toml"
    try:
        if path.resolve() != path or not path.is_file():
            raise OSError
        with path.open("rb") as stream:
            data = stream.read(32769)
        if len(data) > 32768:
            raise ConfigError("agents.toml 不能超过 32 KiB。")
        config = tomllib.loads(data.decode("utf-8-sig"))
    except (OSError, RuntimeError, UnicodeError, tomllib.TOMLDecodeError):
        raise ConfigError("请在工作目录提供有效的 UTF-8 agents.toml。") from None
    entries = config.get("agents")
    if not isinstance(entries, dict) or not entries:
        raise ConfigError("agents.toml 至少需要一个 [agents.名称] 配置。")

    specialists = {}
    for name, entry in entries.items():
        if not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", name) or not isinstance(entry, dict):
            raise ConfigError("专用 Agent 名称须以小写字母开头，最多 32 个字母、数字、下划线或连字符。")
        description, profile, pack = (entry.get(key) for key in ("description", "profile", "prompt_pack"))
        if not all(isinstance(value, str) and value.strip() for value in (description, profile, pack)):
            raise ConfigError(f"专用 Agent {name} 需要填写 description、profile 和 prompt_pack。")
        model_config_names(profile)
        names = entry.get("tools", [])
        if not isinstance(names, list) or not all(
            isinstance(tool, str) and tool in _SPECIALIST_TOOLS for tool in names
        ):
            raise ConfigError(f"专用 Agent {name} 的 tools 仅支持 calculator 和 current_datetime。")
        specialists[name] = Specialist(
            name, description, profile, load_prompt_pack(workspace, name=pack), tools.subset(tuple(dict.fromkeys(names))),
        )
    return specialists


@dataclass(frozen=True)
class Assignment:
    """保留专用 Agent 和实际发送给它的子任务正文。"""

    agent: Specialist
    task: str

    def preview(self) -> str:
        """生成包含专用 Agent、模型配置和任务正文的确认预览。"""
        return f"{self.agent.name}（模型配置 {self.agent.profile}）\n{self.task}"

    def run(self, context: ToolContext) -> dict[str, object]:
        """检查本轮是否中止，执行委派并返回可交给主模型的结果。"""
        if context.check_cancelled is not None:
            context.check_cancelled()
        reply = self.agent.answer(self.task, context)
        return {"agent": self.agent.name, "reply": reply[:_TASK_LIMIT], "truncated": len(reply) > _TASK_LIMIT}


def _read_assignment(arguments: object, specialists: dict[str, Specialist]) -> Assignment:
    """验证委派参数并解析出已配置的专用 Agent。"""
    if not isinstance(arguments, dict) or arguments.keys() != {"agent", "task"}:
        raise ToolError("每项委派需要 agent 和 task 参数。")
    name, task = arguments["agent"], arguments["task"]
    if not isinstance(name, str) or name not in specialists:
        raise ToolError("请选择已配置的专用 Agent。")
    if not isinstance(task, str) or not task.strip() or len(task) > _TASK_LIMIT:
        raise ToolError(f"委派任务须为 1 到 {_TASK_LIMIT} 字符的正文。")
    return Assignment(specialists[name], task)


def build_delegation_tools(workspace: Path, tools: "ToolRegistry", permission: str) -> tuple[Tool, Tool]:
    """按同一组专用 Agent 配置生成单项和并行委派工具。"""
    specialists = _load_specialists(workspace, tools)

    def delegate(arguments: dict[str, object], context: ToolContext) -> str:
        """准备并确认单项委派，再执行任务并返回结果。"""
        assignment = _read_assignment(arguments, specialists)
        agent = assignment.agent
        if permission == "ask":
            _confirm_tool(context, ToolProposal(f"委派给 {agent.name}（模型配置 {agent.profile}）", assignment.task))
        try:
            return json.dumps(assignment.run(context), ensure_ascii=False)
        except ModelError as error:
            raise ToolError(f"专用 Agent {agent.name} 失败：{error}") from None

    def delegate_batch(arguments: dict[str, object], context: ToolContext) -> str:
        """校验两项独立任务并确认批次，再汇总它们的执行结果。"""
        tasks = arguments.get("tasks")
        if arguments.keys() != {"tasks"} or not isinstance(tasks, list) or len(tasks) != _BATCH_SIZE:
            raise ToolError(f"请提供 {_BATCH_SIZE} 项独立子任务。")
        assignments = [_read_assignment(task, specialists) for task in tasks]
        if permission == "ask":
            preview = "\n\n".join(f"子任务 {i} · {item.preview()}" for i, item in enumerate(assignments, 1))
            _confirm_tool(context, ToolProposal("并行委派两项子任务", preview))
        return json.dumps({"tasks": run_batch(assignments, context)}, ensure_ascii=False)

    descriptions = "；".join(f"{name}：{agent.description}" for name, agent in specialists.items())
    properties = {
        "agent": {"type": "string", "enum": list(specialists)},
        "task": {"type": "string", "description": "发送给专用 Agent 的独立任务正文。仅包含解决任务所需的信息。"},
    }
    single = Tool(
        name="delegate_task",
        description=f"把一项独立子任务交给专用 Agent，再用返回结果回答用户。可选 Agent：{descriptions}",
        properties=properties,
        handler=delegate,
        max_argument_chars=_TASK_LIMIT * 12 + 100,
        previews_before_execution=permission == "ask",
        external_output=True,
    )
    batch = Tool(
        name="delegate_tasks",
        description=f"并行委派两项互不依赖的子任务。逐项查看结果和错误，再汇总回答。可选 Agent：{descriptions}",
        properties={"tasks": {
            "type": "array", "minItems": _BATCH_SIZE, "maxItems": _BATCH_SIZE,
            "items": {
                "type": "object", "properties": properties, "required": list(properties), "additionalProperties": False,
            },
        }},
        handler=delegate_batch,
        max_argument_chars=_BATCH_SIZE * single.max_argument_chars,
        previews_before_execution=permission == "ask",
        external_output=True,
    )
    return single, batch
