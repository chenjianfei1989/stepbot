"""注册和调用工具，统一处理配置、审批和脚本子调用。"""

import json
from collections.abc import Callable
from dataclasses import replace
from functools import partial
from time import sleep

from ..config import (
    CALCULATOR_SETTING,
    DATETIME_SETTING,
    DEFAULT_PROFILE,
    HELP_TOOLS_SETTING,
    LOCAL_MCP_SETTING,
    MANAGE_FILES_SETTING,
    PATCH_FILE_SETTING,
    PYTHON_EXTENSIONS_SETTING,
    PYTHON_SETTING,
    READ_FILE_SETTING,
    REMOTE_MCP_SETTING,
    SEARCH_FILES_SETTING,
    SHELL_SETTING,
    TOOL_DEFAULTS,
    TOOL_SCRIPT_SETTING,
    WAIT_MAX_SETTING,
    WAIT_SETTING,
    WEATHER_SETTING,
    WEB_SETTING,
    WRITE_FILE_SETTING,
    model_config_names,
    parse_tool_permission,
    parse_wait_limit,
    read_settings,
)
from ..extensions import EXTENSION_TOOL_PREFIX
from ..extensions.events import EventSubscription, ExtensionEvent, publish_event
from ..extensions.services import ServiceRegistration
from ..model import REQUEST_TIMEOUT, ToolCall
from ..mcp.tools import REMOTE_MCP_TOOL_PREFIX
from ..tool_safety import EXTERNAL_APPROVAL_NOTICE
from ..tool_script import MAX_SCRIPT_ARGUMENT_CHARS, MAX_SCRIPT_STEPS, ToolScriptError, run_tool_script
from . import workspace
from .builtin import CALCULATOR, CURRENT_DATETIME, WAIT_TOOL_NAME, _wait_seconds
from .execution_tools import PYTHON_INFO, RUN_PYTHON, RUN_SHELL
from .file_changes import DELETE_FILE, MOVE_FILE, PATCH_TEXT, WRITE_TEXT
from .files import FILE_INFO, LIST_FILES, READ_TEXT, SEARCH_TEXT
from .help_tools import GET_SETTINGS_NAME, READ_DOCS, SEARCH_DOCS, _get_settings
from .types import APPROVAL_REQUIRED, Tool, ToolContext, ToolError, ToolProposal, _confirm_tool
from .weather import GET_WEATHER
from .web_reader import READ_WEB_PAGE


RUN_SCRIPT_NAME = "run_tool_script"
SCRIPTABLE_TOOLS = frozenset({
    CALCULATOR.name, CURRENT_DATETIME.name, FILE_INFO.name, READ_TEXT.name, PYTHON_INFO.name,
})


class ToolRegistry:
    """注册已启用的工具，并在执行前落实工具权限。"""

    def __init__(
        self, *tools: Tool, ask_tools: frozenset[str] = frozenset(), script_permission: str = "deny",
        subscriptions: tuple[EventSubscription, ...] = (),
        services: tuple[ServiceRegistration, ...] = (),
    ) -> None:
        self._tools = {tool.name: tool for tool in tools}
        self._ask_tools = set(ask_tools)
        self._subscriptions = subscriptions
        self.extension_services = services
        if script_permission != "deny":
            self._tools[RUN_SCRIPT_NAME] = self._script_tool()
            if script_permission == "ask":
                self._ask_tools.add(RUN_SCRIPT_NAME)

    def _script_tool(self) -> Tool:
        """用本次启动已启用的工具生成脚本参数说明。"""
        available = sorted(self._tools.keys() & SCRIPTABLE_TOOLS)
        tool_schema = {"type": "string", "enum": available} if available else {"type": "string"}
        return Tool(
            name=RUN_SCRIPT_NAME,
            description=(
                "按顺序组合已启用的计算或只读工具。"
                f"当前可用工具：{'、'.join(available) or '无'}。"
                "用对象 {\"from\": \"步骤 ID\"} 引用此前步骤的文本结果。"
            ),
            properties={
                "steps": {
                    "type": "array", "minItems": 1, "maxItems": MAX_SCRIPT_STEPS,
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "tool": tool_schema,
                            "arguments": {"type": "object"},
                        },
                        "required": ["id", "tool", "arguments"],
                        "additionalProperties": False,
                    },
                },
                "outputs": {
                    "type": "array", "items": {"type": "string"},
                    "description": "要返回给用户和模型的步骤 ID。",
                },
            },
            handler=self._run_script,
            max_argument_chars=MAX_SCRIPT_ARGUMENT_CHARS,
            external_output=True,
        )

    def _run_script(self, arguments: dict[str, object], context: ToolContext) -> str:
        """脚本只负责组合参数，子调用经过工具注册表的权限检查。"""
        def run_step(name: str, parameters: dict[str, object]) -> dict[str, str]:
            if context.check_cancelled is not None:
                context.check_cancelled()
            call: ToolCall = {
                "id": "script-step", "type": "function",
                "function": {"name": name, "arguments": json.dumps(parameters)},
            }
            return self.run(
                call, wait=context.wait, approve_tool=context.approve_tool,
                check_cancelled=context.check_cancelled,
            )

        try:
            return run_tool_script(
                arguments, available_tools=self._tools.keys() & SCRIPTABLE_TOOLS,
                run_step=run_step, reserve_calls=context.reserve_calls,
            )
        except ToolScriptError as error:
            raise ToolError(str(error)) from None

    @classmethod
    def from_env(cls, profile: str = DEFAULT_PROFILE) -> "ToolRegistry":
        """按每组工具的配置决定是否注册，以及调用前是否需要确认。"""
        settings = read_settings(TOOL_DEFAULTS)
        maximum = parse_wait_limit(settings[WAIT_MAX_SETTING])
        wait_tool = Tool(
            name=WAIT_TOOL_NAME,
            description=f"等待指定的整数秒数，单次最多 {maximum} 秒。等待完成后返回。",
            properties={"seconds": {"type": "integer", "minimum": 1, "maximum": maximum}},
            handler=partial(_wait_seconds, maximum=maximum),
        )
        public_settings: dict[str, object] = {}
        settings_tool = Tool(
            name=GET_SETTINGS_NAME,
            description="查询当前模型配置名称、模型 ID、已启用工具及公开的运行设置。",
            properties={},
            handler=partial(_get_settings, settings=public_settings),
        )
        groups = (
            (CALCULATOR_SETTING, (CALCULATOR,)),
            (DATETIME_SETTING, (CURRENT_DATETIME,)),
            (WEATHER_SETTING, (GET_WEATHER,)),
            (WEB_SETTING, (READ_WEB_PAGE,)),
            (READ_FILE_SETTING, (READ_TEXT,)),
            (WRITE_FILE_SETTING, (WRITE_TEXT,)),
            (PATCH_FILE_SETTING, (PATCH_TEXT,)),
            (SEARCH_FILES_SETTING, (LIST_FILES, SEARCH_TEXT)),
            (MANAGE_FILES_SETTING, (FILE_INFO, MOVE_FILE, DELETE_FILE)),
            (WAIT_SETTING, (wait_tool,)),
            (HELP_TOOLS_SETTING, (READ_DOCS, SEARCH_DOCS, settings_tool)),
            (SHELL_SETTING, (RUN_SHELL,)),
            (PYTHON_SETTING, (PYTHON_INFO, RUN_PYTHON)),
        )
        tools = []
        ask_tools = set()
        for setting_name, group in groups:
            permission = parse_tool_permission(setting_name, settings[setting_name])
            if permission == "deny":
                continue
            tools.extend(group)
            if permission == "ask":
                ask_tools.update(tool.name for tool in group)

        local_mcp_permission = parse_tool_permission(LOCAL_MCP_SETTING, settings[LOCAL_MCP_SETTING])
        if local_mcp_permission != "deny":
            from ..mcp.local import discover_local_tools

            local_tools = discover_local_tools()
            tools.extend(local_tools)
            if local_mcp_permission == "ask":
                ask_tools.update(tool.name for tool in local_tools)

        remote_mcp_permission = parse_tool_permission(REMOTE_MCP_SETTING, settings[REMOTE_MCP_SETTING])
        if remote_mcp_permission != "deny":
            from ..mcp.remote import discover_remote_tools

            remote_tools = discover_remote_tools()
            tools.extend(remote_tools)
            if remote_mcp_permission == "ask":
                ask_tools.update(tool.name for tool in remote_tools)

        subscriptions = ()
        services = ()
        if settings[PYTHON_EXTENSIONS_SETTING].strip():
            from ..extensions.loader import load_extensions

            extensions = load_extensions(workspace.WORKSPACE_ROOT, settings[PYTHON_EXTENSIONS_SETTING])
            tools.extend(extensions.tools)
            ask_tools.update(tool.name for tool in extensions.tools)
            subscriptions = extensions.subscriptions
            services = extensions.services

        script_permission = parse_tool_permission(TOOL_SCRIPT_SETTING, settings[TOOL_SCRIPT_SETTING])
        registry = cls(
            *tools, ask_tools=frozenset(ask_tools), script_permission=script_permission, subscriptions=subscriptions,
            services=services,
        )
        if settings_tool in tools:
            _, model_setting, _ = model_config_names(profile)
            public_settings.update({
                "profile": profile,
                "model": read_settings({model_setting: ""})[model_setting].strip(),
                "enabled_tools": sorted(registry._tools),
                "tools_requiring_approval": sorted(
                    tool.name for tool in registry._tools.values()
                    if tool.name in registry._ask_tools or tool.previews_before_execution
                ),
                "model_request_timeout_seconds": REQUEST_TIMEOUT,
            })
            if wait_tool in tools:
                public_settings["wait_max_seconds"] = maximum
        return registry

    def definitions(self) -> list[dict[str, object]]:
        """返回当前已启用的工具定义。"""
        return [tool.definition() for tool in self._tools.values()]

    def emit_extension_event(self, event: ExtensionEvent) -> None:
        """将对话事件交给当前已加载的扩展。"""
        publish_event(event, self._subscriptions)

    def has_external_output(self, name: str) -> bool:
        """判断工具结果是否可能包含来自文件、命令等外部来源的数据。"""
        tool = self._tools.get(name)
        return tool is not None and tool.external_output

    @property
    def enabled(self) -> bool:
        """返回本次启动是否注册了内置工具。"""
        return bool(self._tools)

    def status(self) -> str:
        """返回内置工具的启用状态。"""
        labels = (
            (CALCULATOR.name, "计算器"),
            (CURRENT_DATETIME.name, "日期时间"),
            (GET_WEATHER.name, "天气查询"),
            (READ_WEB_PAGE.name, "网页读取"),
            (WAIT_TOOL_NAME, "等待"),
            (READ_TEXT.name, "文本读取"),
            (LIST_FILES.name, "文件搜索"),
            (WRITE_TEXT.name, "文本写入"),
            (FILE_INFO.name, "文件管理"),
            (PATCH_TEXT.name, "补丁编辑"),
            (GET_SETTINGS_NAME, "设置与帮助"),
            (RUN_SHELL.name, "Shell 测试"),
            (RUN_PYTHON.name, "Python 执行"),
            (RUN_SCRIPT_NAME, "组合工具脚本"),
            ("mcp_local_word_count", "本地 MCP"),
        )
        states = []
        for name, label in labels:
            tool = self._tools.get(name)
            if tool is None:
                state = "已停用"
            elif name in self._ask_tools or tool.previews_before_execution:
                state = "执行前确认"
            else:
                state = "已启用"
            states.append(f"{label}：{state}")
        remote_names = {name for name in self._tools if name.startswith(REMOTE_MCP_TOOL_PREFIX)}
        if not remote_names:
            remote_state = "已停用"
        elif remote_names <= self._ask_tools:
            remote_state = "执行前确认"
        else:
            remote_state = "已启用"
        states.append(f"远程 MCP：{remote_state}")
        has_extension_tools = any(name.startswith(EXTENSION_TOOL_PREFIX) for name in self._tools)
        if has_extension_tools:
            extension_state = "执行前确认"
        elif self._subscriptions:
            extension_state = "已订阅事件"
        elif self.extension_services:
            extension_state = "后台服务已注册"
        else:
            extension_state = "已停用"
        states.append(f"Python 扩展：{extension_state}")
        return " · ".join(states)

    def run(
        self, call: ToolCall, *, wait: Callable[[int], None] = sleep,
        approve_tool: Callable[[ToolProposal], bool] | None = None,
        check_cancelled: Callable[[], None] | None = None,
        reserve_calls: Callable[[int], bool] | None = None,
        external_warning: bool = False,
    ) -> dict[str, str]:
        """按名称找到已启用的工具，解析参数后返回结果或错误。"""
        function = call["function"]
        tool = self._tools.get(function["name"])
        if tool is None:
            return {"error": "该工具未注册或未启用。"}
        raw_arguments = function["arguments"]
        if len(raw_arguments) > tool.max_argument_chars:
            return {"error": f"工具参数必须是长度不超过 {tool.max_argument_chars} 字符的 JSON 对象。"}
        try:
            arguments = json.loads(raw_arguments)
        except (ValueError, RecursionError):
            return {"error": "工具参数不是有效的 JSON。"}
        if not isinstance(arguments, dict):
            return {"error": f"工具参数必须是长度不超过 {tool.max_argument_chars} 字符的 JSON 对象。"}
        approval = approve_tool
        if tool.previews_before_execution:
            if approve_tool is None:
                return {"error": APPROVAL_REQUIRED}
            if external_warning:
                def approve_with_notice(proposal: ToolProposal) -> bool:
                    return approve_tool(replace(
                        proposal, preview_text=f"{EXTERNAL_APPROVAL_NOTICE}\n{proposal.preview_text}"
                    ))
                approval = approve_with_notice
        try:
            context = ToolContext(wait, approval, check_cancelled, reserve_calls)
            # 提供专用预览的工具会自行请求确认，避免重复询问。
            if tool.name in self._ask_tools and not tool.previews_before_execution:
                _confirm_tool(context, ToolProposal(
                    f"调用工具 {tool.name}",
                    f"参数：{json.dumps(arguments, indent=2)}",
                ))
            return {"result": tool.handler(arguments, context)}
        except ToolError as error:
            return {"error": str(error)}
        except RecursionError:
            return {"error": "工具参数嵌套过深。"}
