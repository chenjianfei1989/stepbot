"""定义命令行参数及允许的启动模式组合。"""

import argparse
from pathlib import Path

from ..config import DEFAULT_PROFILE
from ..logs.runtime_log import DIAGNOSTIC_ID


def parse_args() -> argparse.Namespace:
    """解析启动参数，并检查会话恢复能否与所选模式一起使用。"""
    parser = argparse.ArgumentParser(description="在终端与 StepBot 对话。")
    parser.add_argument("--resume", metavar="会话ID", help="恢复并继续指定的本地会话")
    parser.add_argument(
        "--profile", default=DEFAULT_PROFILE, metavar="名称", help="选择模型配置，默认使用 default"
    )
    # 这些启动选项最多选一个，全部省略时进入普通命令行对话。
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", metavar="问题", help="回答一个问题后退出，使用 - 从标准输入读取")
    mode.add_argument("--configure", action="store_true", help="在终端创建或更新配置目录的 .env")
    mode.add_argument(
        "--credentials", choices=("list", "set-model", "set-db"),
        help="列出已保存的凭据名称，或录入模型密钥和 MySQL 密码",
    )
    mode.add_argument("--tui", action="store_true", help="打开支持多行编辑和历史浏览的终端界面")
    mode.add_argument("--worker", action="store_true", help="常驻处理重复提醒与后台任务，无需对话输入")
    mode.add_argument(
        "--diagnose", nargs="?", const="recent", metavar="ID",
        help="查看最近的运行日志，或按事件、追踪、会话、任务 ID 查询",
    )
    mode.add_argument(
        "--browser", nargs="?", const="chromium", choices=("chromium", "msedge", "chrome"),
        help="打开浏览器测试命令行，可选用本机 Edge 或 Chrome",
    )
    mode.add_argument("--transcribe", type=Path, metavar="音频文件", help="在本机将音频转成文字后退出")
    parser.add_argument("--audio-model", type=Path, metavar="目录", help="指定本地转写模型目录，配合 --transcribe 使用")
    args = parser.parse_args()
    if args.diagnose is not None and args.diagnose != "recent" and not DIAGNOSTIC_ID.fullmatch(args.diagnose):
        parser.error("--diagnose 需要 32 位小写十六进制 ID 或 T 开头的任务编号")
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
        if args.diagnose is not None:
            parser.error("--diagnose 不能和 --resume 一起使用")
        if args.worker:
            parser.error("--worker 不能和 --resume 一起使用")
    return args
