"""按启动配置装配内置工具、MCP 工具和 Python 扩展。"""

from functools import partial
from typing import TYPE_CHECKING

from ..config import (
    CALCULATOR_SETTING,
    DATETIME_SETTING,
    DELEGATION_SETTING,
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
from ..mcp import local, remote
from ..model import REQUEST_TIMEOUT
from . import workspace
from .builtin import CALCULATOR, CURRENT_DATETIME, WAIT_TOOL_NAME, _wait_seconds
from .execution_tools import PYTHON_INFO, RUN_PYTHON, RUN_SHELL
from .file_changes import DELETE_FILE, MOVE_FILE, PATCH_TEXT, WRITE_TEXT
from .files import FILE_INFO, LIST_FILES, READ_TEXT, SEARCH_TEXT
from .help_tools import GET_SETTINGS_NAME, READ_DOCS, SEARCH_DOCS, _get_settings
from .types import Tool
from .weather import GET_WEATHER
from .web_reader import READ_WEB_PAGE

if TYPE_CHECKING:
    from .registry import ToolRegistry


def build_registry(registry_type: "type[ToolRegistry]", profile: str) -> "ToolRegistry":
    """加载启用的工具与扩展，再构造本次会话的工具注册表。"""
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
    tools: list[Tool] = []
    ask_tools: set[str] = set()

    def add_tools(group: tuple[Tool, ...], permission: str) -> None:
        """把启用的工具和对应的审批要求一起加入注册表。"""
        tools.extend(group)
        if permission == "ask":
            ask_tools.update(tool.name for tool in group)

    for setting_name, group in groups:
        permission = parse_tool_permission(setting_name, settings[setting_name])
        if permission != "deny":
            add_tools(group, permission)

    for setting_name, discover in (
        (LOCAL_MCP_SETTING, local.discover_local_tools),
        (REMOTE_MCP_SETTING, remote.discover_remote_tools),
    ):
        permission = parse_tool_permission(setting_name, settings[setting_name])
        if permission != "deny":
            add_tools(discover(), permission)

    subscriptions = ()
    services = ()
    if settings[PYTHON_EXTENSIONS_SETTING].strip():
        from ..extensions.loader import load_extensions

        extensions = load_extensions(workspace.WORKSPACE_ROOT, settings[PYTHON_EXTENSIONS_SETTING])
        add_tools(extensions.tools, "ask")
        subscriptions = extensions.subscriptions
        services = extensions.services

    script_permission = parse_tool_permission(TOOL_SCRIPT_SETTING, settings[TOOL_SCRIPT_SETTING])
    registry = registry_type(
        *tools, ask_tools=frozenset(ask_tools), script_permission=script_permission, subscriptions=subscriptions,
        services=services,
    )
    delegation_permission = parse_tool_permission(DELEGATION_SETTING, settings[DELEGATION_SETTING])
    if delegation_permission != "deny":
        from ..agents.delegation import build_delegation_tools

        for tool in build_delegation_tools(workspace.WORKSPACE_ROOT, registry, delegation_permission):
            registry.register(tool)
    if settings_tool in tools:
        _, model_setting, _ = model_config_names(profile)
        public_settings.update({
            "profile": profile,
            "model": read_settings({model_setting: ""})[model_setting].strip(),
            **registry.tool_settings(),
            "model_request_timeout_seconds": REQUEST_TIMEOUT,
        })
        if wait_tool in tools:
            public_settings["wait_max_seconds"] = maximum
    return registry
