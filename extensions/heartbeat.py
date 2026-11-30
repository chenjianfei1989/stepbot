"""在终端会话运行期间记录后台线程的心跳。"""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from threading import Event, Thread

from stepbot.extensions.services import ServiceFactory
from stepbot.paths import LOG_DIR


_LOG_FILE = LOG_DIR / "extension-heartbeat.jsonl"


def _record(event: str) -> None:
    """追加一行带 UTC 时间的服务事件。"""
    entry = {"timestamp": datetime.now(timezone.utc).isoformat(), "event": event}
    with _LOG_FILE.open("a", encoding="utf-8") as log:
        log.write(json.dumps(entry) + "\n")


@contextmanager
def _heartbeat() -> Iterator[None]:
    """启动心跳线程，退出时通知它结束并等待回收。"""
    _LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    stop = Event()

    def work() -> None:
        """周期性记录心跳，收到停止信号或写日志失败时退出。"""
        while not stop.wait(2):
            try:
                _record("heartbeat")
            except OSError:
                return

    worker = Thread(target=work, name="stepbot-heartbeat", daemon=True)
    _record("started")
    worker.start()
    try:
        yield
    finally:
        stop.set()
        worker.join()
        _record("stopped")


def register_services() -> tuple[ServiceFactory, ...]:
    """声明后台服务的上下文管理器工厂。"""
    return (_heartbeat,)
