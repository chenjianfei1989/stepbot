import argparse
from contextlib import closing

from stepbot.model import ChatMessage, ModelClient, ModelError
from stepbot.session import SessionError, SessionStore


def _show_reply(model: ModelClient, messages: list[ChatMessage]) -> str:
    """逐段打印回复，完整接收后返回可保存的全文。"""
    parts: list[str] = []
    try:
        with closing(model.stream_reply(messages)) as stream:
            for part in stream:
                if not part:
                    continue
                if not parts:
                    print("StepBot：", end="", flush=True)
                parts.append(part)
                print(part, end="", flush=True)
    finally:
        if parts:
            print(flush=True)

    reply = "".join(parts)
    if not reply.strip():
        raise ModelError("模型服务没有返回文本回复。")
    return reply


def main() -> int:
    """运行终端对话循环。"""
    parser = argparse.ArgumentParser(description="在终端与 StepBot 对话。")
    parser.add_argument("--resume", metavar="会话ID", help="恢复并继续指定的本地会话")
    args = parser.parse_args()

    try:
        model = ModelClient.from_env()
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
        print(f"StepBot：{error}")
        return 1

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
            user_message: ChatMessage = {"role": "user", "content": message}
            reply = _show_reply(model, [*history, user_message])
            sessions.append_turn(session_id, len(history) // 2 + 1, message, reply)
        except (ModelError, SessionError) as error:
            print(f"StepBot：{error}")
            continue
        except (EOFError, KeyboardInterrupt):
            print()
            break

        history.extend((user_message, {"role": "assistant", "content": reply}))

    print("StepBot：再见！")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
