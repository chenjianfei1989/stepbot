"""在终端会话的生命周期内运行扩展后台服务。"""

from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, ExitStack, contextmanager

from ..config import ConfigError


ServiceFactory = Callable[[], AbstractContextManager[None]]
ServiceRegistration = tuple[str, ServiceFactory]


@contextmanager
def run_services(services: tuple[ServiceRegistration, ...]) -> Iterator[None]:
    """依次启动服务，并按相反顺序停止已启动的服务。"""
    stack = ExitStack()
    try:
        for name, factory in services:
            try:
                stack.enter_context(factory())
            except Exception as error:
                raise ConfigError(f"无法启动扩展 {name} 的后台服务（{type(error).__name__}）。") from None
        yield
    finally:
        try:
            stack.close()
        except Exception as error:
            raise ConfigError(f"停止扩展后台服务时发生错误（{type(error).__name__}）。") from None
