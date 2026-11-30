# 把命令行参数解析和启动模式选择交给 CLI 模块。
from stepbot.cli.app import main

# 只有直接运行本脚本时，才启动 StepBot。
if __name__ == "__main__":
    # 将 main() 返回的状态码传给终端，例如 0 表示成功。
    raise SystemExit(main())
