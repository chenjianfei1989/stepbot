import argparse
import sys
from contextlib import closing

from stepbot.config import DEFAULT_PROFILE, ConfigError, configure
from stepbot.model import ChatMessage, ModelClient, ModelError
from stepbot.session import SessionError, SessionStore


def _read_reply(
    model: ModelClient, messages: list[ChatMessage], *, show_stream: bool
) -> str:
    """合并模型回复，交互模式下同时逐段显示。"""
    parts: list[str] = []
    try:
        with closing(model.stream_reply(messages)) as stream:
            for part in stream:
                if not part:
                    continue
                if show_stream:
                    if not parts:
                        print("StepBot：", end="", flush=True)
                    print(part, end="", flush=True)
                parts.append(part)
    finally:
        if show_stream and parts:
            print(flush=True)

    reply = "".join(parts)
    if not reply.strip():
        raise ModelError("模型服务没有返回文本回复。")
    return reply


def _answer(
    model: ModelClient,
    sessions: SessionStore,
    session_id: str,
    history: list[ChatMessage],
    message: str,
    *,
    show_stream: bool,
) -> str:
    """请求一轮回复，保存成功后更新会话上下文。"""
    user_message: ChatMessage = {"role": "user", "content": message}
    reply = _read_reply(model, [*history, user_message], show_stream=show_stream)
    sessions.append_turn(session_id, len(history) // 2 + 1, message, reply)
    history.extend((user_message, {"role": "assistant", "content": reply}))
    return reply


def main() -> int:
    """根据命令行参数运行交互式对话或单次问答。"""
    parser = argparse.ArgumentParser(description="在终端与 StepBot 对话。")
    parser.add_argument("--resume", metavar="会话ID", help="恢复并继续指定的本地会话")
    parser.add_argument(
        "--profile", default=DEFAULT_PROFILE, metavar="名称", help="选择模型配置，默认使用 default"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", metavar="问题", help="回答一个问题后退出，使用 - 从标准输入读取")
    mode.add_argument("--configure", action="store_true", help="在终端创建或更新项目的 .env")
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
        sessions = SessionStore()
        history: list[ChatMessage] = []
        if args.resume is None:
            session_id = sessions.create()
            status = "当前会话"
        else:
            session_id = args.resume
            history = sessions.load(session_id)
            status = "已恢复会话"
    except (ModelError, SessionError) as error:
        print(f"StepBot：{error}", file=sys.stdout if question is None else sys.stderr)
        return 1

    if question is not None:
        try:
            reply = _answer(model, sessions, session_id, history, question, show_stream=False)
        except (ModelError, SessionError) as error:
            print(f"StepBot：{error}", file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            return 130
        print(reply)
        return 0

    print("StepBot 已启动。输入 /new 开启新会话，输入 /exit 退出。")
    print(f"StepBot：{status} ID：{session_id}")

    while True:
        try:
            message = input("你：")
            command = message.strip()
            if command == "/exit":
                break
            if command == "/new":
                session_id = sessions.create()
                history.clear()
                print(f"StepBot：已开启新会话，ID：{session_id}")
                continue
            _answer(model, sessions, session_id, history, message, show_stream=True)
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
