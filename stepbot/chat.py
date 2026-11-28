"""管理当前会话，并协调模型请求、工具调用和问答保存。"""

import json
from collections.abc import Callable
from contextlib import closing
from functools import partial
from time import sleep

from .extensions.events import ExtensionEvent
from .knowledge.graph import GraphStore
from .knowledge.graph_commands import manage_graph, parse_graph_command
from .knowledge.memory import MemoryStore
from .knowledge.memory_commands import manage_memories, parse_memory_command
from .knowledge.retrieval.commands import manage_documents, parse_document_command
from .knowledge.retrieval.index import DocumentIndex
from .knowledge.retrieval.text import Match
from .model import ChatMessage, ModelClient, ModelError, ModelMessage, ToolCall
from .prompts import build_system_message, document_prompt
from .scheduling.commands import manage_schedule, parse_schedule_command
from .scheduling.recurring import RecurringScheduler
from .scheduling.scheduler import Scheduler
from .session import SessionError, SessionStore
from .skills.commands import manage_skills, parse_skills_command
from .skills.local import LocalSkills
from .tasks.commands import manage_tasks, parse_tasks_command
from .tasks.worker import TaskQueue
from .tool_safety import EXTERNAL_CONTENT_GUIDANCE, find_suspicious_instructions, terminal_text
from .tools import ToolActivity, ToolRegistry, ToolProposal
from .turn import TurnCancelled, TurnControl

MAX_TOOL_CALLS = 5


class Conversation:
    """记录当前会话的问答历史，并负责完成和保存一轮对话。"""

    def __init__(
        self, model: ModelClient, sessions: SessionStore, resume: str | None, tools: ToolRegistry,
        *, memories: MemoryStore | None = None, documents: DocumentIndex | None = None,
        graph: GraphStore | None = None, skills: LocalSkills | None = None,
        prompt_sections: tuple[str, ...] = (),
        scheduler: Scheduler | None = None,
        recurring: RecurringScheduler | None = None,
        task_queue: TaskQueue | None = None,
    ) -> None:
        self._model = model
        self._sessions = sessions
        self._tools = tools
        self._memories = memories
        self._documents = documents
        self._graph = graph
        self._skills = skills
        self._prompt_sections = prompt_sections
        self._scheduler = scheduler
        self._recurring = recurring
        self._task_queue = task_queue
        self._context_start = 0
        if resume is None:
            self.session_id = sessions.create()
            self.history: list[ChatMessage] = []
        else:
            self.session_id = resume
            self.history = sessions.load(resume)

    def start_new(self) -> None:
        """新建数据库会话，再清空内存历史并重置裁剪位置。"""
        self.session_id = self._sessions.create()
        self.history.clear()
        self._context_start = 0
        if self._skills is not None:
            self._skills.clear()
            self._skills.pending_install = None

    def remember(self, preference: str) -> str:
        """保存显式输入的偏好，成功后返回终端提示。"""
        if self._memories is None:
            raise SessionError("长期记忆尚未初始化。")
        if not preference.strip():
            raise SessionError("用法：/remember 偏好内容")
        self._memories.save(preference)
        return "已保存长期记忆。"

    def memory_command(self, command: str, arguments: str) -> str:
        """在本地处理已识别的长期记忆命令。"""
        if command == "/remember":
            return self.remember(arguments)
        if self._memories is None:
            raise SessionError("长期记忆尚未初始化。")
        return manage_memories(self._memories, arguments)

    def local_data_command(self, command: str) -> Callable[[], str] | None:
        """识别在本地执行的管理命令，交给终端安排执行。"""
        memory_request = parse_memory_command(command)
        if memory_request is not None:
            return partial(self.memory_command, *memory_request)
        document_request = parse_document_command(command)
        if document_request is not None and document_request[0] != "ask":
            return partial(self._manage_documents, *document_request)
        graph_request = parse_graph_command(command)
        if graph_request is not None:
            return partial(self._manage_graph, graph_request)
        skill_request = parse_skills_command(command)
        if skill_request is not None and self._skills is not None:
            return partial(manage_skills, self._skills, skill_request)
        schedule_request = parse_schedule_command(command)
        if schedule_request is not None and self._scheduler is not None:
            return partial(manage_schedule, self._scheduler, schedule_request, self._recurring)
        task_request = parse_tasks_command(command)
        if task_request is not None and self._task_queue is not None:
            return partial(manage_tasks, self._task_queue, task_request)
        return None

    def _manage_graph(self, arguments: str) -> str:
        if self._graph is None:
            raise SessionError("关系图谱尚未初始化。")
        return manage_graph(self._graph, arguments)

    def _manage_documents(self, action: str, argument: str) -> str:
        return manage_documents(self._document_index(), action, argument)

    def _document_index(self) -> DocumentIndex:
        if self._documents is None:
            raise SessionError("本地文档索引尚未初始化。")
        return self._documents

    def history_command(self, command: str) -> str | None:
        """处理 /history 和 /trim，返回轮数说明或用法提示。"""
        words = command.split(maxsplit=1)
        if not words:
            return None
        if words[0] == "/history":
            if len(words) != 1:
                return "用法：/history"
        elif words[0] == "/trim":
            count = words[1] if len(words) == 2 else ""
            if not count.isascii() or not count.isdecimal():
                return "用法：/trim N，N 为要保留的最近轮数，0 表示清空上下文。"
            try:
                keep = int(count)
            except ValueError:
                return "保留轮数过大。"
            self._context_start = max(self._context_start, len(self.history) - keep * 2)
        else:
            return None

        saved_turns = len(self.history) // 2
        context_turns = (len(self.history) - self._context_start) // 2
        return f"已保存 {saved_turns} 轮对话，当前模型上下文保留 {context_turns} 轮。"

    @property
    def tool_status(self) -> str:
        """返回一行工具启用状态，供终端显示。"""
        return self._tools.status()

    def answer(
        self,
        message: str,
        on_chunk: Callable[[str], None] | None = None,
        *,
        control: TurnControl | None = None,
        on_tool: Callable[[ToolActivity], None] | None = None,
        approve_tool: Callable[[ToolProposal], bool] | None = None,
    ) -> str:
        """发送当前问题，按需执行工具，将完整问答保存后返回回复。"""
        user_message: ChatMessage = {"role": "user", "content": message}
        if control is not None:
            control.check()
        session_id = self.session_id
        self._tools.emit_extension_event(ExtensionEvent("turn_started", session_id))
        check_cancelled = control.check if control is not None else None
        document_request = parse_document_command(message)
        matches: list[Match] = []
        question = message
        if document_request is not None and document_request[0] == "ask":
            question = document_request[1]
            matches = self._document_index().search(question, check_cancelled=check_cancelled)
            if not matches:
                reply = "未在本地索引中找到相关片段。"
                if on_chunk is not None:
                    on_chunk(reply)
                self._save_turn(user_message, reply, control)
                return reply
        # 只把裁剪位置之后的历史发给模型，内存仍保留完整历史。
        prompt = document_prompt(question, matches) if matches else question
        messages: list[ModelMessage] = [
            *self.history[self._context_start :], {"role": "user", "content": prompt},
        ]
        context = build_system_message(
            self._prompt_sections,
            preferences=self._memories.recent_preferences() if self._memories is not None else [],
            using_documents=bool(matches),
            skill=self._skills.active if self._skills is not None else None,
        )
        if context is not None:
            messages.insert(0, context)
        definitions = self._tools.definitions()
        replies: list[str] = []
        tool_count = 0
        warnings = tuple(dict.fromkeys(
            warning for match in matches for warning in find_suspicious_instructions(match.chunk.text)
        ))
        if warnings and on_tool is not None:
            on_tool(ToolActivity("local_documents", {"result": f"检索到 {len(matches)} 个片段"}, warnings))
        external_warning = bool(warnings)

        def reserve_calls(count: int) -> bool:
            """让普通调用和脚本子调用共用本轮的次数上限。"""
            nonlocal tool_count
            if tool_count + count > MAX_TOOL_CALLS:
                return False
            tool_count += count
            return True

        try:
            while True:
                # definitions 列出已启用的工具。这里判断本轮是否还剩调用次数。
                has_tool_calls_remaining = tool_count < MAX_TOOL_CALLS
                text, calls = self._read_reply(
                    messages, on_chunk, check_cancelled, definitions, allow_tools=has_tool_calls_remaining
                )
                replies.append(text)
                if not calls:
                    if not text.strip():
                        if tool_count:
                            raise ModelError("模型服务没有根据工具结果返回文本回复。")
                        raise ModelError("模型服务没有返回文本回复。")
                    break
                if not definitions:
                    raise ModelError("模型请求了工具调用，但当前未启用工具。")
                if not has_tool_calls_remaining:
                    raise ModelError(f"本轮已达到 {MAX_TOOL_CALLS} 次工具调用上限。")
                messages.append({"role": "assistant", "content": text or None, "tool_calls": calls})
                for call in calls:
                    if check_cancelled is not None:
                        check_cancelled()
                    if reserve_calls(1):
                        result = self._tools.run(
                            call, wait=control.wait if control else sleep, approve_tool=approve_tool,
                            check_cancelled=check_cancelled,
                            reserve_calls=reserve_calls,
                            external_warning=external_warning,
                        )
                    else:
                        result = {"error": f"本轮已达到 {MAX_TOOL_CALLS} 次工具调用上限，该请求未执行。"}
                    self._tools.emit_extension_event(ExtensionEvent(
                        "tool_finished", session_id, tool_name=call["function"]["name"], success="error" not in result,
                    ))
                    if check_cancelled is not None:
                        check_cancelled()
                    found_warning = self._append_tool_result(messages, call, result, on_tool)
                    external_warning = external_warning or found_warning
        except KeyboardInterrupt:
            raise TurnCancelled from None

        reply = "".join(replies)
        if matches:
            sources = "\n\n检索来源\n" + "\n".join(
                f"[{number}] {terminal_text(match.citation)}" for number, match in enumerate(matches, 1)
            )
            if on_chunk is not None:
                on_chunk(sources)
            reply += sources
        self._save_turn(user_message, reply, control)
        return reply

    def _save_turn(self, user_message: ChatMessage, reply: str, control: TurnControl | None) -> None:
        """先保存整轮问答，再更新当前内存历史。"""
        if control is not None:
            control.begin_save()
        # 一轮包含两条消息。先写数据库，成功后再更新内存历史。
        self._sessions.append_turn(self.session_id, len(self.history) // 2 + 1, user_message["content"], reply)
        self.history.extend((user_message, {"role": "assistant", "content": reply}))
        self._tools.emit_extension_event(ExtensionEvent("turn_saved", self.session_id))

    def _append_tool_result(
        self,
        messages: list[ModelMessage],
        call: ToolCall,
        result: dict[str, str],
        on_tool: Callable[[ToolActivity], None] | None,
    ) -> bool:
        """标记来源、通知终端并追加工具消息，返回本次是否发现可疑内容。"""
        tool_name = call["function"]["name"]
        payload: dict[str, object] = dict(result)
        warnings: tuple[str, ...] = ()
        if "result" in result and self._tools.has_external_output(tool_name):
            warnings = find_suspicious_instructions(result["result"])
            payload["external_content"] = {
                "source": tool_name, "trusted": False, "warnings": warnings,
            }
            if messages[0]["role"] != "system":
                # 来源说明由程序添加，外部文本始终保留在工具消息里。
                messages.insert(0, {"role": "system", "content": EXTERNAL_CONTENT_GUIDANCE})
        if on_tool is not None:
            on_tool(ToolActivity(tool_name, result, warnings))
        messages.append({
            "role": "tool",
            "tool_call_id": call["id"],
            "content": json.dumps(payload, ensure_ascii=False),
        })
        return bool(warnings)

    def _read_reply(
        self,
        messages: list[ModelMessage],
        on_chunk: Callable[[str], None] | None,
        check_cancelled: Callable[[], None] | None,
        definitions: list[dict[str, object]],
        *,
        allow_tools: bool,
    ) -> tuple[str, list[ToolCall]]:
        """读取一次模型响应，返回拼好的文本与完整工具调用列表。"""
        if check_cancelled is not None:
            check_cancelled()
        parts: list[str] = []
        calls: list[ToolCall] = []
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
                    calls.append(item)
        if len({call["id"] for call in calls}) != len(calls):
            raise ModelError("模型服务返回了重复的工具调用 ID。")
        return "".join(parts), calls
