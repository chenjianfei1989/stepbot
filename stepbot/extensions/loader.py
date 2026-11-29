"""加载用户明确配置的 Python 模块，并接入内置工具接口。"""

import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import partial
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from ..config import ConfigError
from ..conversation.turn import TurnCancelled
from ..tools.types import Tool, ToolContext, ToolError
from . import EXTENSION_TOOL_PREFIX
from .events import EVENT_NAMES, EventSubscription
from .services import ServiceRegistration


_MODULE_NAME = re.compile(r"[a-z][a-z0-9_]*")
_TOOL_NAME = re.compile(r"[a-zA-Z0-9_-]{1,64}")


@dataclass(frozen=True)
class ExtensionHooks:
    """汇总已加载模块提供的工具、事件订阅和后台服务。"""

    tools: tuple[Tool, ...] = ()
    subscriptions: tuple[EventSubscription, ...] = ()
    services: tuple[ServiceRegistration, ...] = ()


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


def _read_hooks(path: Path, name: str) -> ExtensionHooks:
    """加载模块，并读取它声明的工具、事件和后台服务。"""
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
        register_events = getattr(module, "register_events", None)
        register_services = getattr(module, "register_services", None)
        if register_tools is None and register_events is None and register_services is None:
            raise ConfigError(f"Python 扩展 {name} 需要提供工具、事件或后台服务注册函数。")
        if register_tools is not None and not callable(register_tools):
            raise ConfigError(f"Python 扩展 {name} 的 register_tools 需要是函数。")
        if register_events is not None and not callable(register_events):
            raise ConfigError(f"Python 扩展 {name} 的 register_events 需要是函数。")
        if register_services is not None and not callable(register_services):
            raise ConfigError(f"Python 扩展 {name} 的 register_services 需要是函数。")
        tools = register_tools() if register_tools is not None else ()
        if not isinstance(tools, (tuple, list)) or not all(isinstance(tool, Tool) for tool in tools):
            raise ConfigError(f"Python 扩展 {name} 的 register_tools() 应返回 Tool 列表或元组。")
        events = register_events() if register_events is not None else {}
        if not isinstance(events, dict) or any(
            event not in EVENT_NAMES or not callable(callback) for event, callback in events.items()
        ):
            raise ConfigError(f"Python 扩展 {name} 的 register_events() 应返回已知事件名与回调的字典。")
        services = register_services() if register_services is not None else ()
        if not isinstance(services, (tuple, list)) or not all(callable(factory) for factory in services):
            raise ConfigError(f"Python 扩展 {name} 的 register_services() 应返回服务工厂列表或元组。")
        return ExtensionHooks(tuple(tools), tuple(events.items()), tuple((name, factory) for factory in services))
    except Exception as error:
        if previous is None:
            sys.modules.pop(import_name, None)
        else:
            sys.modules[import_name] = previous
        if isinstance(error, ConfigError):
            raise
        raise ConfigError(f"无法加载 Python 扩展 {name}（{type(error).__name__}）。") from None


def load_extensions(workspace: Path, configured: str) -> ExtensionHooks:
    """加载配置中的模块，汇总工具、事件订阅和后台服务。"""
    names = tuple(dict.fromkeys(name.strip() for name in configured.split(",") if name.strip()))
    if any(not _MODULE_NAME.fullmatch(name) for name in names):
        raise ConfigError("扩展名称须以小写字母开头，并且只包含小写字母、数字和下划线。")
    directory = workspace.resolve() / "extensions"
    tools = {}
    subscriptions = []
    services = []
    for name in names:
        hooks = _read_hooks(directory / f"{name}.py", name)
        subscriptions.extend(hooks.subscriptions)
        services.extend(hooks.services)
        for tool in hooks.tools:
            full_name = f"{EXTENSION_TOOL_PREFIX}{name}_{tool.name}"
            if not _TOOL_NAME.fullmatch(full_name) or full_name in tools or not callable(tool.handler):
                raise ConfigError(f"Python 扩展 {name} 的工具名称、处理函数或重名配置无效。")
            tools[full_name] = replace(
                tool, name=full_name, handler=partial(_run_handler, tool.handler),
                previews_before_execution=False, external_output=True,
            )
    return ExtensionHooks(tuple(tools.values()), tuple(subscriptions), tuple(services))
