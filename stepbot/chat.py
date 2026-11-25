"""供不同终端入口共用的会话与问答逻辑。"""

from collections.abc import Callable
from contextlib import closing
from threading import Event, Lock

from .model import ChatMessage, ModelClient, ModelError
from .session import SessionStore


class TurnCancelled(Exception):
    """本轮回复在保存前被用户中止。"""


class TurnControl:
    """协调终端界面的取消操作和工作线程的写库操作。"""

    def __init__(self) -> None:
        self._cancelled = Event()
        self._lock = Lock()
        self._saving = False

    @property
    def cancelled(self) -> bool:
        return self._cancelled.is_set()

    def cancel(self) -> bool:
        """在本轮开始写库前请求中止。"""
        with self._lock:
            if self._saving:
                return False
            self._cancelled.set()
            return True

    def check(self) -> None:
        """在收到新片段时停止已取消的回复。"""
        if self.cancelled:
            raise TurnCancelled

    def begin_save(self) -> None:
        """确认本轮仍可保存，并结束可取消阶段。"""
        with self._lock:
            self.check()
            self._saving = True


class Conversation:
    """维护当前会话的上下文并保存已完成的问答。"""

    def __init__(self, model: ModelClient, sessions: SessionStore, resume: str | None) -> None:
        self._model = model
        self._sessions = sessions
        if resume is None:
            self.session_id = sessions.create()
            self.history: list[ChatMessage] = []
        else:
            self.session_id = resume
            self.history = sessions.load(resume)

    def start_new(self) -> None:
        """创建独立的会话，清空当前上下文。"""
        self.session_id = self._sessions.create()
        self.history.clear()

    def answer(
        self,
        message: str,
        on_chunk: Callable[[str], None] | None = None,
        *,
        control: TurnControl | None = None,
    ) -> str:
        """接收完整回复并保存，接收期间可逐段通知调用方。"""
        user_message: ChatMessage = {"role": "user", "content": message}
        if control is not None:
            control.check()
        messages = [*self.history, user_message]
        parts: list[str] = []
        try:
            with closing(
                self._model.stream_reply(
                    messages, check_cancelled=control.check if control is not None else None
                )
            ) as stream:
                for part in stream:
                    if control is not None:
                        control.check()
                    if part:
                        parts.append(part)
                        if on_chunk is not None:
                            on_chunk(part)
        except KeyboardInterrupt:
            raise TurnCancelled from None

        reply = "".join(parts)
        if not reply.strip():
            raise ModelError("模型服务没有返回文本回复。")
        if control is not None:
            control.begin_save()
        self._sessions.append_turn(self.session_id, len(self.history) // 2 + 1, message, reply)
        self.history.extend((user_message, {"role": "assistant", "content": reply}))
        return reply
