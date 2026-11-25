from stepbot.model import ModelClient, ModelError


def main() -> int:
    """运行终端对话循环。"""
    try:
        model = ModelClient.from_env()
    except ModelError as error:
        print(f"StepBot：{error}")
        return 1

    print("StepBot 已启动。输入 /exit 退出。")

    while True:
        try:
            message = input("你：")
            if message.strip() == "/exit":
                break
            reply = model.reply(message)
        except ModelError as error:
            print(f"StepBot：{error}")
            continue
        except (EOFError, KeyboardInterrupt):
            print()
            break

        print(f"StepBot：{reply}")

    print("StepBot：再见！")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
