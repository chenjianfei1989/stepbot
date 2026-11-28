import argparse
import sys
import warnings
from getpass import GetPassWarning, getpass
from pathlib import Path
from queue import Empty, Queue
from threading import Thread

from stepbot.chat import Conversation, TurnCancelled, TurnControl, ToolApproval
from stepbot.config import DEFAULT_PROFILE, ConfigError, configure, model_config_names
from stepbot.credentials import CredentialError, DB_PASSWORD_SETTING, list_credentials, save_credential
from stepbot.graph import GraphStore
from stepbot.memory import MemoryStore
from stepbot.model import ModelClient, ModelError
from stepbot.retrieval.index import DocumentIndex
from stepbot.session import SessionError, SessionStore
from stepbot.tools import ToolActivity, ToolRegistry, ToolProposal, workspace


def _show_reply(conversation: Conversation, message: str) -> None:
    """逐段显示本轮回复，并处理工具确认。生成期间按 Ctrl+C 可停止本轮。"""
    control = TurnControl()
    updates: Queue[str | ToolActivity | ToolApproval | Exception | None] = Queue()

    def confirm_tool(proposal: ToolProposal) -> bool:
        approval = ToolApproval(proposal)
        # 将确认请求交给主线程显示，后台线程等待用户选择。
        updates.put(approval)
        return approval.wait(control)

    def receive_reply() -> None:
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


def _manage_credentials(action: str, profile: str) -> None:
    """列出已保存的名称，或用隐藏输入录入并更新一项凭据。"""
    if action == "list":
        names = list_credentials()
        print("\n".join(names) if names else "凭据库中还没有已保存的凭据。")
        return

    name = DB_PASSWORD_SETTING if action == "set-db" else model_config_names(profile)[2]
    if not sys.stdin.isatty():
        raise CredentialError("请在交互式终端录入凭据。")
    with warnings.catch_warnings():
        # getpass 无法关闭回显时会回退到普通输入，此处直接中止。
        warnings.simplefilter("error", GetPassWarning)
        try:
            value = getpass(f"请输入 {name}：")
            confirmation = getpass("请再输入一次：")
        except GetPassWarning:
            raise CredentialError("当前终端无法隐藏凭据输入。") from None
    if value != confirmation:
        raise CredentialError("两次输入不一致，凭据未保存。")
    save_credential(name, value)
    print(f"已保存凭据 {name}。")


def _parse_args() -> argparse.Namespace:
    """解析启动参数，并检查会话恢复能否与所选模式一起使用。"""
    parser = argparse.ArgumentParser(description="在终端与 StepBot 对话。")
    parser.add_argument("--resume", metavar="会话ID", help="恢复并继续指定的本地会话")
    parser.add_argument(
        "--profile", default=DEFAULT_PROFILE, metavar="名称", help="选择模型配置，默认使用 default"
    )
    # 这些启动选项最多选一个，全部省略时进入普通命令行对话。
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", metavar="问题", help="回答一个问题后退出，使用 - 从标准输入读取")
    mode.add_argument("--configure", action="store_true", help="在终端创建或更新项目的 .env")
    mode.add_argument(
        "--credentials", choices=("list", "set-model", "set-db"),
        help="列出已保存的凭据名称，或录入模型密钥和 MySQL 密码",
    )
    mode.add_argument("--tui", action="store_true", help="打开支持多行编辑和历史浏览的终端界面")
    mode.add_argument(
        "--browser", nargs="?", const="chromium", choices=("chromium", "msedge", "chrome"),
        help="打开浏览器测试命令行，可选用本机 Edge 或 Chrome",
    )
    mode.add_argument("--transcribe", type=Path, metavar="音频文件", help="在本机将音频转成文字后退出")
    parser.add_argument("--audio-model", type=Path, metavar="目录", help="指定本地转写模型目录，配合 --transcribe 使用")
    args = parser.parse_args()
    if args.audio_model is not None and args.transcribe is None:
        parser.error("--audio-model 需要和 --transcribe 一起使用")
    if args.resume is not None:
        if args.credentials:
            parser.error("--credentials 不能和 --resume 一起使用")
        if args.configure:
            parser.error("--configure 不能和 --resume 一起使用")
        if args.browser:
            parser.error("--browser 不能和 --resume 一起使用")
        if args.transcribe is not None:
            parser.error("--transcribe 不能和 --resume 一起使用")
    return args


def _run_credentials(action: str, profile: str) -> int:
    """处理凭据命令的退出状态。"""
    try:
        _manage_credentials(action, profile)
    except (ConfigError, CredentialError) as error:
        print(f"StepBot：{error}", file=sys.stderr)
        return 2
    except (EOFError, KeyboardInterrupt):
        print("\nStepBot：凭据录入已取消。", file=sys.stderr)
        return 130
    return 0


def _run_configuration(profile: str) -> int:
    """运行配置向导并返回对应的退出码。"""
    try:
        configure(profile)
    except ConfigError as error:
        print(f"StepBot：{error}", file=sys.stderr)
        return 2
    except (EOFError, KeyboardInterrupt):
        print("\nStepBot：配置已取消。", file=sys.stderr)
        return 130
    return 0


def _read_once_question(question: str) -> str:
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


def _run_once(conversation: Conversation, question: str, *, tools_enabled: bool) -> int:
    """运行一次问答，将回复和工具提示分别写到标准输出和标准错误。"""
    if tools_enabled:
        print(f"StepBot：{conversation.tool_status}", file=sys.stderr)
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


def _run_interactive(conversation: Conversation, *, resumed: bool) -> int:
    """在普通终端循环读取消息，处理聊天命令并显示回复。"""
    status = "已恢复会话" if resumed else "当前会话"
    print("StepBot 已启动。输入 /new 开启新会话，输入 /exit 退出。")
    print("回复生成时按 Ctrl+C 可中止本轮。")
    print("输入 /history 查看历史大小，输入 /trim N 保留最近 N 轮上下文。")
    print("输入 /remember 偏好内容保存长期记忆，输入 /memory 查看或管理。")
    print("输入 /docs 查看文档索引，使用 /docs ask 问题查询已导入的资料。")
    print("输入 /graph 查看关系图谱命令。")
    print(f"StepBot：{conversation.tool_status}")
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


def main() -> int:
    """准备所需资源，然后进入用户选择的启动模式。"""
    args = _parse_args()
    if args.credentials:
        return _run_credentials(args.credentials, args.profile)
    if args.configure:
        return _run_configuration(args.profile)
    if args.browser:
        from stepbot.browser_demo import run_browser_demo

        return run_browser_demo(args.browser)
    if args.transcribe is not None:
        from stepbot.audio import DEFAULT_MODEL_DIR, run_transcription

        return run_transcription(args.transcribe, args.audio_model or DEFAULT_MODEL_DIR)

    question: str | None = args.once
    if question is not None:
        try:
            question = _read_once_question(question)
        except ConfigError as error:
            print(f"StepBot：{error}", file=sys.stderr)
            return 2
        except KeyboardInterrupt:
            return 130

    try:
        model = ModelClient.from_env(args.profile)
        tools = ToolRegistry.from_env(args.profile)
        sessions = SessionStore()
        memories = MemoryStore(sessions.cursor)
        documents = DocumentIndex(sessions.cursor, workspace.WORKSPACE_ROOT)
        graph = GraphStore(sessions.cursor, workspace.WORKSPACE_ROOT)
        conversation = Conversation(
            model, sessions, args.resume, tools, memories=memories, documents=documents, graph=graph,
        )
    except (ConfigError, ModelError, SessionError) as error:
        print(f"StepBot：{error}", file=sys.stdout if question is None else sys.stderr)
        return 1

    if question is not None:
        return _run_once(conversation, question, tools_enabled=tools.enabled)
    if args.tui:
        from stepbot.tui import ChatApp

        ChatApp(conversation, args.profile).run()
        return 0
    return _run_interactive(conversation, resumed=args.resume is not None)


if __name__ == "__main__":
    raise SystemExit(main())
