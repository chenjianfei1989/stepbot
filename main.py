from stepbot.model import ChatMessage, ModelClient, ModelError


def main() -> int:
    """运行终端对话循环。"""
    try:
        model = ModelClient.from_env()
    except ModelError as error:
        print(f"StepBot：{error}")
        return 1

    history: list[ChatMessage] = []
    print("StepBot 已启动。输入 /new 开启新会话，输入 /exit 退出。")

    while True:
        try:
            message = input("你：")
            command = message.strip()
            if command == "/exit":
                break
            if command == "/new":
                history.clear()
                print("StepBot：已开启新会话。")
                continue
            user_message: ChatMessage = {"role": "user", "content": message}
            reply = model.reply([*history, user_message])
        except ModelError as error:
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
