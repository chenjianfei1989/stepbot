"""注册和调用工具，统一处理审批和脚本子调用。"""

import json
from collections.abc import Callable
from dataclasses import replace
from time import sleep

from ..config import DEFAULT_PROFILE
from ..extensions import EXTENSION_TOOL_PREFIX
from ..extensions.events import EventSubscription, ExtensionEvent, publish_event
from ..extensions.services import ServiceRegistration
from ..logs.runtime_log import log_operation
from ..mcp.tools import REMOTE_MCP_TOOL_PREFIX
from ..model import ToolCall
from ..tool_safety import EXTERNAL_APPROVAL_NOTICE
from ..tool_script import MAX_SCRIPT_ARGUMENT_CHARS, MAX_SCRIPT_STEPS, ToolScriptError, run_tool_script
from .activity import ToolActivity
from .builtin import CALCULATOR, CURRENT_DATETIME, WAIT_TOOL_NAME
from .execution_tools import PYTHON_INFO, RUN_PYTHON, RUN_SHELL
from .file_changes import DELETE_FILE, MOVE_FILE, PATCH_TEXT, WRITE_TEXT
from .files import FILE_INFO, LIST_FILES, READ_TEXT
from .help_tools import GET_SETTINGS_NAME
from .setup import build_registry
from .status import format_status_table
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
        """注册工具、审批要求和扩展钩子，按权限加入脚本工具。"""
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
            """将脚本中的单步参数交回注册表，并沿用当前审批和中止回调。"""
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
        """从启动配置创建工具注册表。"""
        return build_registry(cls, profile)

    def tool_settings(self) -> dict[str, list[str]]:
        """返回可公开的工具名称和需要审批的工具名称。"""
        return {
            "enabled_tools": sorted(self._tools),
            "tools_requiring_approval": sorted(
                tool.name for tool in self._tools.values()
                if tool.name in self._ask_tools or tool.previews_before_execution
            ),
        }

    def definitions(self) -> list[dict[str, object]]:
        """返回当前已启用的工具定义。"""
        return [tool.definition() for tool in self._tools.values()]

    def subset(self, names: tuple[str, ...]) -> "ToolRegistry":
        """复制选中的已启用工具，并保留这些工具的确认要求。"""
        selected = [self._tools[name] for name in names if name in self._tools]
        return ToolRegistry(*selected, ask_tools=frozenset(self._ask_tools.intersection(names)))

    def register(self, tool: Tool) -> None:
        """向启动时装配的注册表添加一个工具。"""
        if tool.name in self._tools:
            raise ValueError(f"工具名称重复：{tool.name}。")
        self._tools[tool.name] = tool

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

    def status(self, width: int = 88) -> str:
        """按使用状态分组，返回供终端显示的工具表格。"""
        labels = (
            (CALCULATOR.name, "计算器"),
            (CURRENT_DATETIME.name, "日期时间"),
            (GET_WEATHER.name, "天气查询"),
            (READ_WEB_PAGE.name, "网页读取"),
            (WAIT_TOOL_NAME, "等待"),
            (READ_TEXT.name, "文本读取"),
            (LIST_FILES.name, "文件搜索"),
            (WRITE_TEXT.name, "文本写入"),
            (FILE_INFO.name, "文件管理（查询）"),
            (MOVE_FILE.name, "移动文件"),
            (DELETE_FILE.name, "删除文件"),
            (PATCH_TEXT.name, "补丁编辑"),
            (GET_SETTINGS_NAME, "设置与帮助"),
            (RUN_SHELL.name, "Shell 测试"),
            (RUN_PYTHON.name, "Python 执行"),
            (RUN_SCRIPT_NAME, "组合工具脚本"),
            ("delegate_task", "Agent 委派"),
            ("mcp_local_word_count", "本地 MCP"),
        )
        groups: dict[str, list[str]] = {"已启用": [], "执行前确认": [], "已停用": []}
        for name, label in labels:
            tool = self._tools.get(name)
            if tool is None:
                state = "已停用"
            elif name in self._ask_tools or tool.previews_before_execution:
                state = "执行前确认"
            else:
                state = "已启用"
            groups[state].append(label)
        remote_names = {name for name in self._tools if name.startswith(REMOTE_MCP_TOOL_PREFIX)}
        if not remote_names:
            remote_state = "已停用"
        elif remote_names <= self._ask_tools:
            remote_state = "执行前确认"
        else:
            remote_state = "已启用"
        groups[remote_state].append("远程 MCP")
        has_extension_tools = any(name.startswith(EXTENSION_TOOL_PREFIX) for name in self._tools)
        extension_label = "Python 扩展"
        if has_extension_tools:
            extension_state = "执行前确认"
        elif self._subscriptions:
            extension_state = "已启用"
            extension_label += "（已订阅事件）"
        elif self.extension_services:
            extension_state = "已启用"
            extension_label += "（后台服务已注册）"
        else:
            extension_state = "已停用"
        groups[extension_state].append(extension_label)
        return format_status_table(groups, width)

    def run(
        self, call: ToolCall, *, wait: Callable[[int], None] = sleep,
        approve_tool: Callable[[ToolProposal], bool] | None = None,
        check_cancelled: Callable[[], None] | None = None,
        reserve_calls: Callable[[int], bool] | None = None,
        external_warning: bool = False,
        on_activity: Callable[[ToolActivity], None] | None = None,
    ) -> dict[str, str]:
        """按名称找到已启用的工具，解析参数后返回结果或错误。"""
        tool = self._tools.get(call["function"]["name"])
        with log_operation("tool_call", tool_name=tool.name if tool else "unregistered") as operation:
            result = self._execute(
                tool, call["function"]["arguments"], wait=wait, approve_tool=approve_tool,
                check_cancelled=check_cancelled, reserve_calls=reserve_calls,
                external_warning=external_warning, on_activity=on_activity,
            )
            if "error" in result:
                operation.status = "failed"
            return result

    def _execute(
        self,
        tool: Tool | None,
        raw_arguments: str,
        *,
        wait: Callable[[int], None],
        approve_tool: Callable[[ToolProposal], bool] | None,
        check_cancelled: Callable[[], None] | None,
        reserve_calls: Callable[[int], bool] | None,
        external_warning: bool,
        on_activity: Callable[[ToolActivity], None] | None,
    ) -> dict[str, str]:
        """解析工具参数，完成权限与确认检查，再调用工具处理函数。"""
        if tool is None:
            return {"error": "该工具未注册或未启用。"}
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
                    """在工具的原有预览上加入外部内容提醒，再交给终端审批。"""
                    return approve_tool(replace(
                        proposal, preview_text=f"{EXTERNAL_APPROVAL_NOTICE}\n{proposal.preview_text}"
                    ))
                approval = approve_with_notice
        try:
            def report_progress(message: str) -> None:
                """把工具进度包装成可由终端显示的活动事件。"""
                if on_activity is not None:
                    on_activity(ToolActivity(tool.name, {"progress": message}))

            context = ToolContext(wait, approval, check_cancelled, reserve_calls, report_progress)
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
