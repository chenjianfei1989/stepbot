"""协调单轮对话的中止、保存和工具确认。"""

from threading import Event, Lock

from ..tools.types import ToolProposal


class TurnCancelled(Exception):
    """用户中止了尚未开始写入数据库的这轮问答。"""


class TurnControl:
    """在线程之间传递中止信号，并用同一把锁协调中止和保存。"""

    def __init__(self) -> None:
        """初始化本轮中止信号和协调保存用的锁。"""
        self._cancelled = Event()
        self._lock = Lock()
        self._saving = False

    @property
    def cancelled(self) -> bool:
        """判断本轮是否已收到中止信号。"""
        return self._cancelled.is_set()

    def cancel(self) -> bool:
        """请求中止本轮。已开始写入数据库时返回 False。"""
        with self._lock:
            if self._saving:
                return False
            self._cancelled.set()
            return True

    def check(self) -> None:
        """检查是否收到中止信号，已中止时抛出 TurnCancelled。"""
        if self.cancelled:
            raise TurnCancelled

    def wait(self, seconds: int) -> None:
        """等待指定时长，收到中止信号时立即结束。"""
        if self._cancelled.wait(seconds):
            raise TurnCancelled

    def begin_save(self) -> None:
        """确认本轮未被中止，然后标记为开始保存。"""
        with self._lock:
            self.check()
            self._saving = True


class ToolApproval:
    """保存工具操作预览，让后台线程等待用户的确认结果。"""

    def __init__(self, proposal: ToolProposal) -> None:
        """保存工具预览，初始化等待用户决定所需的信号。"""
        self.proposal = proposal
        self._ready = Event()
        self._approved = False

    def respond(self, approved: bool) -> None:
        """保存用户的审批决定并唤醒等待工具的线程。"""
        self._approved = approved
        self._ready.set()

    def wait(self, control: TurnControl) -> bool:
        """等待审批结果，期间定期检查本轮是否已中止。"""
        while not self._ready.wait(0.1):
            control.check()
        control.check()
        return self._approved
