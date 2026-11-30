"""按启动配置选择后台任务的领取方式。"""

from collections.abc import Callable

from ..config import ConfigError, read_settings
from .store import ClaimedTask, TaskStore


BACKEND_SETTING = "STEPBOT_TASK_BACKEND"
URL_SETTING = "STEPBOT_RABBITMQ_URL"


def load_task_dispatch(store: TaskStore) -> Callable[[str], ClaimedTask | None] | None:
    """根据运行配置选用 MySQL 直接领取或 RabbitMQ 派发。"""
    settings = read_settings({BACKEND_SETTING: "mysql", URL_SETTING: ""})
    backend = settings[BACKEND_SETTING].strip().lower()
    if backend == "mysql":
        return None
    if backend != "rabbitmq":
        raise ConfigError(f"{BACKEND_SETTING} 只支持 mysql 或 rabbitmq。")
    try:
        from .rabbitmq import RabbitTaskDispatch
    except ModuleNotFoundError as error:
        if error.name != "pika":
            raise
        raise ConfigError("RabbitMQ 队列需要 Pika，请用 uv run --extra rabbitmq python main.py 启动。") from None
    return RabbitTaskDispatch(store, settings[URL_SETTING].strip()).claim
