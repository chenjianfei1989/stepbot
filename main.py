import argparse

from stepbot.model import ChatMessage, ModelClient, ModelError
from stepbot.session import SessionError, SessionStore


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
            reply = model.reply([*history, user_message])
            sessions.append_turn(session_id, len(history) // 2 + 1, message, reply)
        except (ModelError, SessionError) as error:
            print(f"StepBot：{error}")
            continue
        except (EOFError, KeyboardInterrupt):
            print()
            break

        history.extend((user_message, {"role": "assistant", "content": reply}))
        print(f"StepBot：{reply}")

    print("StepBot：再见！")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
