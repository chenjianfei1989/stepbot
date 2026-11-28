"""在没有对话输入的终端中运行持久化后台任务。"""

import signal
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from time import sleep

from ..config import PYTHON_EXTENSIONS_SETTING, read_settings
from ..extensions.loader import load_extensions
from ..extensions.services import run_services
from ..scheduling.recurring import RecurringScheduler
from ..tasks.worker import TaskQueue


@contextmanager
def _stop_on_signal() -> Iterator[Callable[[], bool]]:
    """把退出信号转成停止请求，避免信号反复打断清理过程。"""
    stopping = False

    def request_stop(_signum: int, _frame: object) -> None:
        nonlocal stopping
        # 信号处理器只设置标志，关闭服务和等待线程由主循环处理。
        stopping = True

    signals = [signal.SIGINT, signal.SIGTERM]
    if hasattr(signal, "SIGBREAK"):
        signals.append(signal.SIGBREAK)
    previous = {}
    try:
        for signum in signals:
            previous[signum] = signal.signal(signum, request_stop)
        yield lambda: stopping
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


def run_worker(workspace: Path, recurring: RecurringScheduler, tasks: TaskQueue) -> int:
    """处理重复提醒和后台问答，收到信号后等已开始的工作收尾。"""
    with _stop_on_signal() as stopping:
        configured = read_settings({PYTHON_EXTENSIONS_SETTING: ""})[PYTHON_EXTENSIONS_SETTING]
        services = load_extensions(workspace, configured).services
        if stopping():
            return 0
        with run_services(services):
            if stopping():
                return 0
            with recurring.running(), tasks.running():
                print("StepBot：常驻进程已启动。按 Ctrl+C 正常退出。", flush=True)
                try:
                    while not stopping():
                        sleep(0.2)
                finally:
                    tasks.request_stop()
                    recurring.request_stop()
                print("StepBot：正在退出，等待已开始的任务收尾。", flush=True)
        print("StepBot：常驻进程已停止。", flush=True)
    return 0
