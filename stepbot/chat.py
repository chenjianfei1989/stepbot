"""供不同终端入口共用的会话与问答逻辑。"""

import json
from collections.abc import Callable
from contextlib import closing
from threading import Event, Lock

from .model import ChatMessage, ModelClient, ModelError, ModelMessage, ToolCall
from .session import SessionStore
from .tools import ToolActivity, ToolRegistry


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

    def __init__(
        self, model: ModelClient, sessions: SessionStore, resume: str | None, tools: ToolRegistry
    ) -> None:
        self._model = model
        self._sessions = sessions
        self._tools = tools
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

    @property
    def tool_status(self) -> str:
        """返回当前计算器的配置状态。"""
        return "计算器：已启用（由模型按需调用）" if self._tools.calculator_enabled else "计算器：已停用"

    def answer(
        self,
        message: str,
        on_chunk: Callable[[str], None] | None = None,
        *,
        control: TurnControl | None = None,
        on_tool: Callable[[ToolActivity], None] | None = None,
    ) -> str:
        """接收完整回复并保存，接收期间可逐段通知调用方。"""
        user_message: ChatMessage = {"role": "user", "content": message}
        if control is not None:
            control.check()
        messages: list[ModelMessage] = [*self.history, user_message]
        definitions = self._tools.definitions()
        check_cancelled = control.check if control is not None else None
        try:
            reply, call = self._read_reply(messages, on_chunk, check_cancelled, definitions)
            if call is not None:
                if not definitions:
                    raise ModelError("模型请求了工具调用，但当前未启用工具。")
                if check_cancelled is not None:
                    check_cancelled()
                result = self._tools.run(call)
                if check_cancelled is not None:
                    check_cancelled()
                if on_tool is not None:
                    on_tool(ToolActivity(call["function"]["name"], result))
                follow_up: list[ModelMessage] = [
                    *messages,
                    {"role": "assistant", "content": reply or None, "tool_calls": [call]},
                    {
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "content": json.dumps(result, ensure_ascii=False),
                    },
                ]
                final_text, extra_call = self._read_reply(
                    follow_up, on_chunk, check_cancelled, definitions, allow_tools=False
                )
                if extra_call is not None:
                    raise ModelError("当前每轮对话仅支持一次工具调用。")
                if not final_text.strip():
                    raise ModelError("模型服务没有根据工具结果返回文本回复。")
                reply += final_text
        except KeyboardInterrupt:
            raise TurnCancelled from None

        if not reply.strip():
            raise ModelError("模型服务没有返回文本回复。")
        if control is not None:
            control.begin_save()
        self._sessions.append_turn(self.session_id, len(self.history) // 2 + 1, message, reply)
        self.history.extend((user_message, {"role": "assistant", "content": reply}))
        return reply

    def _read_reply(
        self,
        messages: list[ModelMessage],
        on_chunk: Callable[[str], None] | None,
        check_cancelled: Callable[[], None] | None,
        definitions: list[dict[str, object]],
        *,
        allow_tools: bool = True,
    ) -> tuple[str, ToolCall | None]:
        """收集一次回复中的文本和工具调用。"""
        parts: list[str] = []
        call = None
        with closing(
            self._model.stream_reply(
                messages, check_cancelled=check_cancelled, tools=definitions, allow_tools=allow_tools
            )
        ) as stream:
            for item in stream:
                if check_cancelled is not None:
                    check_cancelled()
                if isinstance(item, str):
                    if item:
                        parts.append(item)
                        if on_chunk is not None:
                            on_chunk(item)
                else:
                    call = item
        return "".join(parts), call
