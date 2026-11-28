"""加载用户明确配置的 Python 模块，并接入内置工具接口。"""

import re
import sys
from collections.abc import Callable
from dataclasses import replace
from functools import partial
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from ..config import ConfigError
from ..tools.types import Tool, ToolContext, ToolError
from ..turn import TurnCancelled
from . import EXTENSION_TOOL_PREFIX


_MODULE_NAME = re.compile(r"[a-z][a-z0-9_]*")
_TOOL_NAME = re.compile(r"[a-zA-Z0-9_-]{1,64}")


def _run_handler(
    handler: Callable[[dict[str, object], ToolContext], str], arguments: dict[str, object], context: ToolContext,
) -> str:
    """把扩展异常转换为工具错误，保留正常的中止信号。"""
    try:
        result = handler(arguments, context)
    except (ToolError, TurnCancelled):
        raise
    except Exception:
        raise ToolError("Python 扩展工具执行失败。") from None
    if not isinstance(result, str):
        raise ToolError("Python 扩展工具需要返回字符串。")
    return result


def _read_tools(path: Path, name: str) -> tuple[Tool, ...]:
    """按本地文件加载模块，并读取 register_tools() 的返回值。"""
    import_name = f"_stepbot_extension_{name}"
    previous = sys.modules.get(import_name)
    try:
        if path.resolve() != path or not path.is_file():
            raise ConfigError(f"找不到本地 Python 扩展：extensions/{name}.py。")
        spec = spec_from_file_location(import_name, path)
        if spec is None or spec.loader is None:
            raise ConfigError(f"无法为 Python 扩展建立模块：{name}。")
        module = module_from_spec(spec)
        sys.modules[import_name] = module
        spec.loader.exec_module(module)
        register_tools = getattr(module, "register_tools", None)
        if not callable(register_tools):
            raise ConfigError(f"Python 扩展 {name} 需要提供 register_tools()。")
        tools = register_tools()
        if not isinstance(tools, (tuple, list)) or not all(isinstance(tool, Tool) for tool in tools):
            raise ConfigError(f"Python 扩展 {name} 的 register_tools() 应返回 Tool 列表或元组。")
        return tuple(tools)
    except Exception as error:
        if previous is None:
            sys.modules.pop(import_name, None)
        else:
            sys.modules[import_name] = previous
        if isinstance(error, ConfigError):
            raise
        raise ConfigError(f"无法加载 Python 扩展 {name}（{type(error).__name__}）。") from None


def load_extension_tools(workspace: Path, configured: str) -> tuple[Tool, ...]:
    """加载逗号分隔的模块，为工具分配名称并保留既有审批。"""
    names = tuple(dict.fromkeys(name.strip() for name in configured.split(",") if name.strip()))
    if any(not _MODULE_NAME.fullmatch(name) for name in names):
        raise ConfigError("扩展名称须以小写字母开头，并且只包含小写字母、数字和下划线。")
    directory = workspace.resolve() / "extensions"
    tools = {}
    for name in names:
        for tool in _read_tools(directory / f"{name}.py", name):
            full_name = f"{EXTENSION_TOOL_PREFIX}{name}_{tool.name}"
            if not _TOOL_NAME.fullmatch(full_name) or full_name in tools or not callable(tool.handler):
                raise ConfigError(f"Python 扩展 {name} 的工具名称、处理函数或重名配置无效。")
            tools[full_name] = replace(
                tool, name=full_name, handler=partial(_run_handler, tool.handler),
                previews_before_execution=False, external_output=True,
            )
    return tuple(tools.values())
