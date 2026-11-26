"""支持多行输入、会话浏览和流式回复的终端界面。"""

from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Button, Static, TextArea

from .chat import Conversation, TurnCancelled, TurnControl, WriteApproval
from .model import ModelError
from .session import SessionError
from .tools import ToolActivity, WriteProposal


class ChatApp(App[None]):
    """显示当前会话并在后台处理模型请求。"""

    CSS = """
    Screen {
        padding: 0 1;
    }
    #session {
        height: auto;
        padding: 0 1;
        color: $text-muted;
    }
    #history {
        height: 1fr;
        border: round $primary;
    }
    .message {
        height: auto;
        padding: 0 1;
        margin-bottom: 1;
    }
    .user {
        background: $panel;
    }
    #activity, #tool-activity {
        height: auto;
        padding: 0 1;
        color: $text-muted;
    }
    #composer {
        height: 6;
    }
    #controls, #write-controls {
        height: auto;
    }
    #controls Button, #write-controls Button {
        min-width: 0;
        width: 1fr;
        margin-right: 1;
    }
    """
    BINDINGS = [
        Binding("ctrl+s", "send", "发送", priority=True),
        Binding("escape", "stop", "停止回复", priority=True),
        Binding("ctrl+q", "close_chat", "退出", priority=True),
    ]

    def __init__(self, conversation: Conversation, profile: str) -> None:
        super().__init__()
        self._conversation = conversation
        self._profile = profile
        self._busy = False
        self._active_turn: TurnControl | None = None
        self._write_approval: WriteApproval | None = None

    def compose(self) -> ComposeResult:
        yield Static(self._session_label(), id="session", markup=False)
        with VerticalScroll(id="history", can_focus=True):
            for message in self._conversation.history:
                label = "你" if message["role"] == "user" else "StepBot"
                yield Static(
                    f"{label}：{message['content']}",
                    classes=f"message {message['role']}",
                    markup=False,
                )
        yield Static(self._conversation.tool_status, id="tool-activity", markup=False)
        yield Static("就绪", id="activity", markup=False)
        yield TextArea(id="composer", placeholder="输入消息，回车换行")
        with Horizontal(id="write-controls"):
            yield Button("确认写入", id="approve-write", variant="warning")
            yield Button("拒绝写入", id="reject-write")
        with Horizontal(id="controls"):
            yield Button("发送 Ctrl+S", id="send", variant="primary")
            yield Button("停止 Esc", id="stop", disabled=True)
            yield Button("新会话", id="new")
            yield Button("退出 Ctrl+Q", id="quit")

    def on_mount(self) -> None:
        self.query_one("#write-controls", Horizontal).display = False
        self.query_one("#history", VerticalScroll).anchor()
        self.query_one("#composer", TextArea).focus()

    def _session_label(self) -> str:
        return f"StepBot  ·  模型配置 {self._profile}  ·  会话 ID {self._conversation.session_id}"

    def _set_activity(self, text: str, *, busy: bool = False) -> None:
        self._busy = busy
        self.query_one("#activity", Static).update(text)
        for button_id in ("send", "new", "quit"):
            self.query_one(f"#{button_id}", Button).disabled = busy
        self.query_one("#stop", Button).disabled = self._active_turn is None

    @on(Button.Pressed, "#send")
    async def send_button(self) -> None:
        await self.action_send()

    async def action_send(self) -> None:
        if self._busy:
            return
        editor = self.query_one("#composer", TextArea)
        message = editor.text
        command = message.strip()
        if not command:
            return
        if command == "/new":
            self.start_new_session()
            return
        if command == "/exit":
            self.action_close_chat()
            return

        turn = TurnControl()
        self._active_turn = turn
        self._set_activity("模型正在生成回复…", busy=True)
        self.query_one("#tool-activity", Static).update(self._conversation.tool_status)
        editor.text = ""
        editor.focus()
        response = Static("", classes="message assistant", markup=False)
        await self.query_one("#history", VerticalScroll).mount(
            Static(f"你：{message}", classes="message user", markup=False), response
        )
        self._ask_model(message, response, turn)

    @work(thread=True)
    def _ask_model(self, message: str, response: Static, turn: TurnControl) -> None:
        """在工作线程接收回复，通过界面线程更新显示。"""
        parts: list[str] = []

        def show_chunk(part: str) -> None:
            parts.append(part)
            self.call_from_thread(self._show_chunk, turn, response, "StepBot：" + "".join(parts))

        def show_tool(activity: ToolActivity) -> None:
            self.call_from_thread(self._show_tool, turn, activity)

        def confirm_write(proposal: WriteProposal) -> bool:
            approval = WriteApproval(proposal)
            self.call_from_thread(self._show_write_approval, turn, approval)
            return approval.wait(turn)

        try:
            self._conversation.answer(
                message, show_chunk, control=turn, on_tool=show_tool, approve_write=confirm_write
            )
        except TurnCancelled:
            return
        except (ModelError, SessionError) as error:
            if not turn.cancelled:
                self.call_from_thread(self._finish_turn, turn, str(error))
        else:
            self.call_from_thread(self._finish_turn, turn, "回复已保存")

    def _show_chunk(self, turn: TurnControl, response: Static, text: str) -> None:
        if self._active_turn is turn:
            response.update(text)

    def _show_tool(self, turn: TurnControl, activity: ToolActivity) -> None:
        if self._active_turn is turn:
            self.query_one("#tool-activity", Static).update(
                f"{self._conversation.tool_status}\n{activity}"
            )

    def _finish_turn(self, turn: TurnControl, status: str) -> None:
        if self._active_turn is turn:
            self._answer_write_approval(False)
            self._active_turn = None
            self._set_activity(status)

    async def _show_write_approval(self, turn: TurnControl, approval: WriteApproval) -> None:
        if self._active_turn is not turn:
            return
        self._write_approval = approval
        history = self.query_one("#history", VerticalScroll)
        preview = Static(approval.proposal.preview(), classes="message", markup=False)
        await history.mount(preview)
        if self._write_approval is approval:
            self.query_one("#activity", Static).update("请查看写入预览，然后确认或拒绝。")
            self.query_one("#write-controls", Horizontal).display = True

    def _answer_write_approval(self, approved: bool) -> None:
        if self._write_approval is not None:
            self._write_approval.respond(approved)
            self._write_approval = None
            self.query_one("#write-controls", Horizontal).display = False

    @on(Button.Pressed, "#approve-write")
    def approve_write(self) -> None:
        self._answer_write_approval(True)

    @on(Button.Pressed, "#reject-write")
    def reject_write(self) -> None:
        self._answer_write_approval(False)

    @on(Button.Pressed, "#stop")
    def stop_button(self) -> None:
        self.action_stop()

    def action_stop(self) -> None:
        turn = self._active_turn
        if turn is None:
            return
        if turn.cancel():
            self._finish_turn(turn, "已中止本轮，未保存这轮对话。")
            self.query_one("#composer", TextArea).focus()
        else:
            self.query_one("#activity", Static).update("正在保存已生成的回复…")

    @on(Button.Pressed, "#new")
    def start_new_session(self) -> None:
        if not self._busy:
            self._set_activity("正在创建新会话…", busy=True)
            self._create_session()

    @work(thread=True)
    def _create_session(self) -> None:
        """在后台创建会话，成功后清理界面中的旧记录。"""
        try:
            self._conversation.start_new()
        except SessionError as error:
            self.call_from_thread(self._set_activity, str(error))
        else:
            self.call_from_thread(self._reset_view)

    async def _reset_view(self) -> None:
        history = self.query_one("#history", VerticalScroll)
        await history.remove_children()
        history.anchor()
        self.query_one("#session", Static).update(self._session_label())
        self.query_one("#tool-activity", Static).update(self._conversation.tool_status)
        editor = self.query_one("#composer", TextArea)
        editor.text = ""
        editor.focus()
        self._set_activity("已开启新会话")

    @on(Button.Pressed, "#quit")
    def quit_button(self) -> None:
        self.action_close_chat()

    def action_close_chat(self) -> None:
        if not self._busy:
            self.exit()
