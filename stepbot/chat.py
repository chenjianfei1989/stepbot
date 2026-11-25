"""供不同终端入口共用的会话与问答逻辑。"""

from collections.abc import Callable
from contextlib import closing

from .model import ChatMessage, ModelClient, ModelError
from .session import SessionStore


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

    def answer(self, message: str, on_chunk: Callable[[str], None] | None = None) -> str:
        """接收完整回复并保存，接收期间可逐段通知调用方。"""
        user_message: ChatMessage = {"role": "user", "content": message}
        parts: list[str] = []
        with closing(self._model.stream_reply([*self.history, user_message])) as stream:
            for part in stream:
                if part:
                    parts.append(part)
                    if on_chunk is not None:
                        on_chunk(part)

        reply = "".join(parts)
        if not reply.strip():
            raise ModelError("模型服务没有返回文本回复。")
        self._sessions.append_turn(self.session_id, len(self.history) // 2 + 1, message, reply)
        self.history.extend((user_message, {"role": "assistant", "content": reply}))
        return reply
