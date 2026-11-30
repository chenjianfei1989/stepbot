"""用 Textual 显示历史、回复片段和工具活动，并支持多行输入。"""

from collections.abc import Callable

from textual import events, on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Button, Static, TextArea

from ..conversation.chat import Conversation
from ..conversation.turn import ToolApproval, TurnCancelled, TurnControl
from ..model import ModelError
from ..session import SessionError
from ..tools import ToolActivity, ToolProposal


class ChatApp(App[None]):
    """接收用户操作，在后台请求模型，再把结果更新到终端界面。"""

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
    #activity, #tool-status, #tool-activity {
        height: auto;
        padding: 0 1;
        color: $text-muted;
    }
    #composer {
        height: 6;
    }
    #controls, #approval-controls {
        height: auto;
    }
    #controls Button, #approval-controls Button {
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
        """保存会话和模型配置，并初始化忙碌状态与审批状态。"""
        super().__init__()
        self._conversation = conversation
        self._profile = profile
        self._busy = False
        self._active_turn: TurnControl | None = None
        self._tool_approval: ToolApproval | None = None

    def compose(self) -> ComposeResult:
        """布置会话标识、聊天历史、工具状态、输入框和操作按钮。"""
        yield Static(self._session_label(), id="session", markup=False)
        with VerticalScroll(id="history", can_focus=True):
            for message in self._conversation.history:
                label = "你" if message["role"] == "user" else "StepBot"
                yield Static(
                    f"{label}：{message['content']}",
                    classes=f"message {message['role']}",
                    markup=False,
                )
        yield Static(id="tool-status", markup=False)
        yield Static(id="tool-activity", markup=False)
        yield Static("就绪", id="activity", markup=False)
        yield TextArea(
            id="composer", placeholder="回车换行，/history、/trim N、/memory、/docs、/graph、/skills、/schedule、/tasks",
        )
        with Horizontal(id="approval-controls"):
            yield Button("确认操作", id="approve-tool", variant="warning")
            yield Button("拒绝操作", id="reject-tool")
        with Horizontal(id="controls"):
            yield Button("发送 Ctrl+S", id="send", variant="primary")
            yield Button("停止 Esc", id="stop", disabled=True)
            yield Button("新会话", id="new")
            yield Button("退出 Ctrl+Q", id="quit")

    def on_mount(self) -> None:
        """界面挂载后初始化工具表，并把输入焦点交给编辑框。"""
        self.query_one("#approval-controls", Horizontal).display = False
        self.query_one("#tool-activity", Static).display = False
        self._show_tool_status(self.size.width)
        self.query_one("#history", VerticalScroll).anchor()
        self.query_one("#composer", TextArea).focus()

    def on_resize(self, event: events.Resize) -> None:
        """窗口尺寸变化后重新排版工具状态表。"""
        self._show_tool_status(event.size.width)

    def _show_tool_status(self, width: int) -> None:
        """按窗口宽度计算工具表可用列数并更新组件。"""
        for status in self.query("#tool-status").results(Static):
            # 屏幕和状态组件各占两列留白。
            status.update(self._conversation.tool_status(width - 4))

    def _session_label(self) -> str:
        """拼出顶部显示的模型配置名和会话 ID。"""
        return f"StepBot  ·  模型配置 {self._profile}  ·  会话 ID {self._conversation.session_id}"

    def _set_activity(self, text: str, *, busy: bool = False) -> None:
        """更新提示文字，并根据忙碌状态调整按钮是否可用。"""
        self._busy = busy
        self.query_one("#activity", Static).update(text)
        for button_id in ("send", "new", "quit"):
            self.query_one(f"#{button_id}", Button).disabled = busy
        self.query_one("#stop", Button).disabled = self._active_turn is None

    @on(Button.Pressed, "#send")
    async def send_button(self) -> None:
        """将发送按钮的点击交给统一的提交入口。"""
        await self.action_send()

    async def action_send(self) -> None:
        """读取输入，分流本地命令和历史命令，或启动一轮模型回复。"""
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

        local_command = self._conversation.local_data_command(command)
        if local_command is not None:
            editor.text = ""
            editor.focus()
            self._set_activity("正在处理本地命令…", busy=True)
            self._run_local_command(local_command)
            return

        history_status = self._conversation.history_command(command)
        if history_status is not None:
            editor.text = ""
            self._set_activity(history_status)
            return

        turn = TurnControl()
        self._active_turn = turn
        self._set_activity("模型正在生成回复…", busy=True)
        self.query_one("#tool-activity", Static).display = False
        editor.text = ""
        editor.focus()
        response = Static("", classes="message assistant", markup=False)
        await self.query_one("#history", VerticalScroll).mount(
            Static(f"你：{message}", classes="message user", markup=False), response
        )
        self._ask_model(message, response, turn)

    @work(thread=True)
    def _ask_model(self, message: str, response: Static, turn: TurnControl) -> None:
        """在后台读取模型回复，把新文本、工具活动和确认请求交回界面线程。"""
        parts: list[str] = []

        def show_chunk(part: str) -> None:
            """收集流式片段，再用目前收到的全文刷新界面。"""
            parts.append(part)
            # 后台线程接收文本片段，界面线程负责更新显示。
            self.call_from_thread(self._show_chunk, turn, response, "StepBot：" + "".join(parts))

        def show_tool(activity: ToolActivity) -> None:
            """把后台产生的工具活动交给界面线程显示。"""
            self.call_from_thread(self._show_tool, turn, activity)

        def confirm_tool(proposal: ToolProposal) -> bool:
            """在界面线程展示审批预览，等待用户确认、拒绝或中止。"""
            approval = ToolApproval(proposal)
            self.call_from_thread(self._show_tool_approval, turn, approval)
            return approval.wait(turn)

        try:
            self._conversation.answer(
                message, show_chunk, control=turn, on_tool=show_tool, approve_tool=confirm_tool
            )
        except TurnCancelled:
            return
        except (ModelError, SessionError) as error:
            if not turn.cancelled:
                self.call_from_thread(self._finish_turn, turn, str(error))
        else:
            self.call_from_thread(self._finish_turn, turn, "回复已保存")

    def _show_chunk(self, turn: TurnControl, response: Static, text: str) -> None:
        """仅在回复仍属于当前轮次时更新其文本。"""
        if self._active_turn is turn:
            response.update(text)

    async def _show_tool(self, turn: TurnControl, activity: ToolActivity) -> None:
        """显示当前轮次的工具活动，并把并行委派详情放进聊天历史。"""
        if self._active_turn is not turn:
            return
        summary = str(activity)
        if activity.name == "delegate_tasks" and "result" in activity.outcome:
            # 长的子任务结果放到可滚动的对话区，保留底部输入空间。
            await self.query_one("#history", VerticalScroll).mount(
                Static(summary, classes="message", markup=False)
            )
            summary = "已显示并行委派结果"
        if self._active_turn is turn:
            activity_panel = self.query_one("#tool-activity", Static)
            activity_panel.update(summary)
            activity_panel.display = True

    @work(thread=True)
    def _run_local_command(self, command: Callable[[], str]) -> None:
        """在后台处理本地记忆、文档和图谱命令。"""
        try:
            result = command()
        except SessionError as error:
            result = f"StepBot：{error}"
        self.call_from_thread(self._show_local_result, result)

    async def _show_local_result(self, result: str) -> None:
        """把多行列表放入可滚动区域，单行状态留在提示区。"""
        if "\n" in result:
            await self.query_one("#history", VerticalScroll).mount(
                Static(f"StepBot：{result}", classes="message", markup=False)
            )
            self._set_activity("已显示结果")
        else:
            self._set_activity(result)

    def _finish_turn(self, turn: TurnControl, status: str) -> None:
        """结束当前轮次，关闭待确认操作并更新状态提示。"""
        if self._active_turn is turn:
            self._answer_tool_approval(False)
            self._active_turn = None
            self._set_activity(status)

    async def _show_tool_approval(self, turn: TurnControl, approval: ToolApproval) -> None:
        """保存当前审批请求，在聊天区挂载预览并显示确认按钮。"""
        if self._active_turn is not turn:
            return
        self._tool_approval = approval
        history = self.query_one("#history", VerticalScroll)
        preview = Static(approval.proposal.preview(), classes="message", markup=False)
        await history.mount(preview)
        if self._tool_approval is approval:
            self.query_one("#activity", Static).update(
                f"请查看预览，确认或拒绝「{approval.proposal.action}」。"
            )
            self.query_one("#approval-controls", Horizontal).display = True

    def _answer_tool_approval(self, approved: bool) -> None:
        """向等待线程返回审批决定，再隐藏确认控件。"""
        if self._tool_approval is not None:
            self._tool_approval.respond(approved)
            self._tool_approval = None
            self.query_one("#approval-controls", Horizontal).display = False

    @on(Button.Pressed, "#approve-tool")
    def approve_tool(self) -> None:
        """接受当前待确认的工具操作。"""
        self._answer_tool_approval(True)

    @on(Button.Pressed, "#reject-tool")
    def reject_tool(self) -> None:
        """拒绝当前待确认的工具操作。"""
        self._answer_tool_approval(False)

    @on(Button.Pressed, "#stop")
    def stop_button(self) -> None:
        """把停止按钮的点击交给统一的中止入口。"""
        self.action_stop()

    def action_stop(self) -> None:
        """请求中止当前问答，或提示已经进入保存阶段。"""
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
        """界面空闲时在后台创建新会话。"""
        if not self._busy:
            self._set_activity("正在创建新会话…", busy=True)
            self._create_session()

    @work(thread=True)
    def _create_session(self) -> None:
        """在后台创建新会话，创建成功后切换界面到新会话。"""
        try:
            self._conversation.start_new()
        except SessionError as error:
            self.call_from_thread(self._set_activity, str(error))
        else:
            self.call_from_thread(self._reset_view)

    async def _reset_view(self) -> None:
        """清除旧会话的界面内容并显示新会话标识。"""
        history = self.query_one("#history", VerticalScroll)
        await history.remove_children()
        history.anchor()
        self.query_one("#session", Static).update(self._session_label())
        self.query_one("#tool-activity", Static).display = False
        editor = self.query_one("#composer", TextArea)
        editor.text = ""
        editor.focus()
        self._set_activity("已开启新会话")

    @on(Button.Pressed, "#quit")
    def quit_button(self) -> None:
        """将退出按钮的点击交给统一的退出入口。"""
        self.action_close_chat()

    def action_close_chat(self) -> None:
        """在界面空闲时退出终端应用。"""
        if not self._busy:
            self.exit()
