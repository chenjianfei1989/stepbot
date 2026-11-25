def main() -> None:
    """运行终端对话循环。"""
    print("StepBot 已启动。输入 /exit 退出。")

    while True:
        try:
            message = input("你：")
        except (EOFError, KeyboardInterrupt):
            print()
            break

        if message.strip() == "/exit":
            break

        print(f"StepBot：收到「{message}」")

    print("StepBot：再见！")


if __name__ == "__main__":
    main()
