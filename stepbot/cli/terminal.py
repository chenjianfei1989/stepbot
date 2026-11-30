"""处理普通终端中的交互对话和单次问答。"""

import sys
from queue import Empty, Queue
from shutil import get_terminal_size
from threading import Thread

from ..config import ConfigError
from ..conversation.chat import Conversation
from ..conversation.turn import ToolApproval, TurnCancelled, TurnControl
from ..model import ModelError
from ..session import SessionError
from ..tools import ToolActivity, ToolProposal


def _show_reply(conversation: Conversation, message: str) -> None:
    """逐段显示本轮回复，并处理工具确认。生成期间按 Ctrl+C 可停止本轮。"""
    control = TurnControl()
    updates: Queue[str | ToolActivity | ToolApproval | Exception | None] = Queue()

    def confirm_tool(proposal: ToolProposal) -> bool:
        """把工具预览交给终端主线程，等待用户作出决定。"""
        approval = ToolApproval(proposal)
        # 将确认请求交给主线程显示，后台线程等待用户选择。
        updates.put(approval)
        return approval.wait(control)

    def receive_reply() -> None:
        """在后台生成一轮回复，将结果、错误或结束信号放进队列。"""
        try:
            conversation.answer(
                message, updates.put, control=control, on_tool=updates.put, approve_tool=confirm_tool
            )
        except Exception as error:
            updates.put(error)
        else:
            updates.put(None)

    started = False
    try:
        Thread(target=receive_reply, daemon=True).start()
        while True:
            try:
                # 短时等待后回到循环，让主线程在模型迟迟未回复时也能处理 Ctrl+C。
                update = updates.get(timeout=0.1)
                if update is None:
                    return
                if isinstance(update, Exception):
                    raise update
                if isinstance(update, ToolApproval):
                    if started:
                        print(flush=True)
                        started = False
                    print(update.proposal.preview(), flush=True)
                    try:
                        approved = input(f"确认{update.proposal.action}？[y/N] ").strip().lower() == "y"
                    except EOFError:
                        approved = False
                    update.respond(approved)
                    continue
                if isinstance(update, ToolActivity):
                    if started:
                        print(flush=True)
                        started = False
                    print(f"StepBot：{update}", flush=True)
                    continue
                if not started:
                    print("StepBot：", end="", flush=True)
                    started = True
                print(update, end="", flush=True)
            except Empty:
                continue
            except KeyboardInterrupt:
                if control.cancel():
                    raise TurnCancelled from None
    finally:
        if started:
            print(flush=True)


def read_once_question(question: str) -> str:
    """准备单次问答的终端编码，并读取参数或标准输入中的问题。"""
    # 输出重定向到文件或管道时使用 UTF-8，避免中文回复被错误编码。
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    if not sys.stderr.isatty():
        sys.stderr.reconfigure(encoding="utf-8")
    if question == "-":
        try:
            if not sys.stdin.isatty():
                sys.stdin.reconfigure(encoding="utf-8-sig")
            question = sys.stdin.read()
        except (OSError, UnicodeError):
            raise ConfigError("无法读取标准输入，请检查输入是否为 UTF-8。") from None
    if not question.strip():
        raise ConfigError("单次问答需要一个非空问题。")
    return question


def run_once(conversation: Conversation, question: str, *, tools_enabled: bool) -> int:
    """运行一次问答，将回复和工具提示分别写到标准输出和标准错误。"""
    if tools_enabled:
        print(conversation.tool_status(get_terminal_size().columns), file=sys.stderr)
    try:
        reply = conversation.answer(
            question, on_tool=lambda activity: print(f"StepBot：{activity}", file=sys.stderr)
        )
    except (ModelError, SessionError) as error:
        print(f"StepBot：{error}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, TurnCancelled):
        return 130
    print(reply)
    return 0


def run_interactive(conversation: Conversation, *, resumed: bool) -> int:
    """在普通终端循环读取消息，处理聊天命令并显示回复。"""
    status = "已恢复会话" if resumed else "当前会话"
    print("StepBot 已启动。输入 /new 开启新会话，输入 /exit 退出。")
    print("回复生成时按 Ctrl+C 可中止本轮。")
    print("输入 /history 查看历史大小，输入 /trim N 保留最近 N 轮上下文。")
    print("输入 /remember 偏好内容保存长期记忆，输入 /memory 查看或管理。")
    print("输入 /docs 查看文档索引，使用 /docs ask 问题查询已导入的资料。")
    print("输入 /graph 查看关系图谱命令。")
    print("输入 /skills 查看本地技能。")
    print("输入 /schedule 查看定时任务命令。")
    print("输入 /tasks 提交或查询后台问答任务。")
    print(conversation.tool_status(get_terminal_size().columns))
    print(f"StepBot：{status} ID：{conversation.session_id}")

    while True:
        try:
            message = input("你：")
            command = message.strip()
            if command == "/exit":
                break
            if command == "/new":
                conversation.start_new()
                print(f"StepBot：已开启新会话，ID：{conversation.session_id}")
                continue
            local_command = conversation.local_data_command(command)
            if local_command is not None:
                print(f"StepBot：{local_command()}")
                continue
            history_status = conversation.history_command(command)
            if history_status is not None:
                print(f"StepBot：{history_status}")
                continue
            _show_reply(conversation, message)
        except TurnCancelled:
            print("StepBot：已中止本轮，未保存这轮对话。")
            continue
        except (ModelError, SessionError) as error:
            print(f"StepBot：{error}")
            continue
        except (EOFError, KeyboardInterrupt):
            print()
            break

    print("StepBot：再见！")
    return 0
