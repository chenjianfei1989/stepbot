"""定义扩展可以订阅的问答和工具事件。"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, get_args


EventName = Literal["turn_started", "turn_saved", "tool_finished"]
EVENT_NAMES = frozenset(get_args(EventName))


@dataclass(frozen=True)
class ExtensionEvent:
    """提供事件名称和会话标识，工具事件另附工具名与成功状态。"""

    name: EventName
    session_id: str
    tool_name: str | None = None
    success: bool | None = None


EventCallback = Callable[[ExtensionEvent], None]
EventSubscription = tuple[EventName, EventCallback]


def publish_event(event: ExtensionEvent, subscriptions: tuple[EventSubscription, ...]) -> None:
    """按加载顺序通知订阅者，单个回调失败时继续分派。"""
    for name, callback in subscriptions:
        if name == event.name:
            try:
                callback(event)
            except Exception:
                # 观察事件的扩展异常不影响问答或其他订阅者。
                continue
