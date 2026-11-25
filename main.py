import argparse
import sys

from stepbot.chat import Conversation
from stepbot.config import DEFAULT_PROFILE, ConfigError, configure
from stepbot.model import ModelClient, ModelError
from stepbot.session import SessionError, SessionStore


def _show_reply(conversation: Conversation, message: str) -> None:
    """在普通命令行逐段打印回复。"""
    started = False

    def show_chunk(part: str) -> None:
        nonlocal started
        if not started:
            print("StepBot：", end="", flush=True)
            started = True
        print(part, end="", flush=True)

    try:
        conversation.answer(message, show_chunk)
    finally:
        if started:
            print(flush=True)


def main() -> int:
    """根据参数运行普通命令行、终端界面或单次问答。"""
    parser = argparse.ArgumentParser(description="在终端与 StepBot 对话。")
    parser.add_argument("--resume", metavar="会话ID", help="恢复并继续指定的本地会话")
    parser.add_argument(
        "--profile", default=DEFAULT_PROFILE, metavar="名称", help="选择模型配置，默认使用 default"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", metavar="问题", help="回答一个问题后退出，使用 - 从标准输入读取")
    mode.add_argument("--configure", action="store_true", help="在终端创建或更新项目的 .env")
    mode.add_argument("--tui", action="store_true", help="打开支持多行编辑和历史浏览的终端界面")
    args = parser.parse_args()
    if args.configure:
        if args.resume is not None:
            parser.error("--configure 不能和 --resume 一起使用")
        try:
            configure(args.profile)
        except ConfigError as error:
            print(f"StepBot：{error}", file=sys.stderr)
            return 2
        except (EOFError, KeyboardInterrupt):
            print("\nStepBot：配置已取消。", file=sys.stderr)
            return 130
        return 0

    question: str | None = args.once

    if question is not None:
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
                print("StepBot：无法读取标准输入，请检查输入是否为 UTF-8。", file=sys.stderr)
                return 2
            except KeyboardInterrupt:
                return 130
        if not question.strip():
            print("StepBot：单次问答需要一个非空问题。", file=sys.stderr)
            return 2

    try:
        model = ModelClient.from_env(args.profile)
        conversation = Conversation(model, SessionStore(), args.resume)
    except (ModelError, SessionError) as error:
        print(f"StepBot：{error}", file=sys.stdout if question is None else sys.stderr)
        return 1

    if question is not None:
        try:
            reply = conversation.answer(question)
        except (ModelError, SessionError) as error:
            print(f"StepBot：{error}", file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            return 130
        print(reply)
        return 0

    if args.tui:
        from stepbot.tui import ChatApp

        ChatApp(conversation, args.profile).run()
        return 0

    status = "已恢复会话" if args.resume is not None else "当前会话"
    print("StepBot 已启动。输入 /new 开启新会话，输入 /exit 退出。")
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
            _show_reply(conversation, message)
        except (ModelError, SessionError) as error:
            print(f"StepBot：{error}")
            continue
        except (EOFError, KeyboardInterrupt):
            print()
            break

    print("StepBot：再见！")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
