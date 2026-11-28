"""从工作区加载专用 Agent，并把一项委派的结果返回主 Agent。"""

import json
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from .config import ConfigError, model_config_names
from .model import ModelClient, ModelError, ModelMessage, read_model_reply
from .prompts import build_system_message, load_prompt_pack
from .tools.builtin import CALCULATOR, CURRENT_DATETIME
from .tools.types import Tool, ToolContext, ToolError, ToolProposal, _confirm_tool

if TYPE_CHECKING:
    from .tools import ToolRegistry


_SPECIALIST_TOOLS = {CALCULATOR.name, CURRENT_DATETIME.name}
_TASK_LIMIT = 8000
_TOOL_LIMIT = 3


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


def build_delegation_tool(workspace: Path, tools: "ToolRegistry", permission: str) -> Tool:
    """按已验证的 Agent 名单生成主 Agent 使用的委派工具。"""
    specialists = _load_specialists(workspace, tools)

    def delegate(arguments: dict[str, object], context: ToolContext) -> str:
        name, task = arguments.get("agent"), arguments.get("task")
        if arguments.keys() != {"agent", "task"} or not isinstance(name, str) or name not in specialists:
            raise ToolError("请选择已配置的专用 Agent，并提供 task 参数。")
        if not isinstance(task, str) or not task.strip() or len(task) > _TASK_LIMIT:
            raise ToolError(f"委派任务须为 1 到 {_TASK_LIMIT} 字符的正文。")
        agent = specialists[name]
        if permission == "ask":
            _confirm_tool(context, ToolProposal(f"委派给 {name}（模型配置 {agent.profile}）", task))
        try:
            reply = agent.answer(task, context)
        except ModelError as error:
            raise ToolError(f"专用 Agent {name} 失败：{error}") from None
        return json.dumps(
            {"agent": name, "reply": reply[:_TASK_LIMIT], "truncated": len(reply) > _TASK_LIMIT}, ensure_ascii=False,
        )

    descriptions = "；".join(f"{name}：{agent.description}" for name, agent in specialists.items())
    return Tool(
        name="delegate_task",
        description=f"把一项独立子任务交给专用 Agent，再用返回结果回答用户。可选 Agent：{descriptions}",
        properties={
            "agent": {"type": "string", "enum": list(specialists)},
            "task": {"type": "string", "description": "发送给专用 Agent 的独立任务正文。仅包含解决任务所需的信息。"},
        },
        handler=delegate,
        max_argument_chars=_TASK_LIMIT * 12 + 100,
        previews_before_execution=permission == "ask",
        external_output=True,
    )
