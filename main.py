import argparse
import sys
import warnings
from getpass import GetPassWarning, getpass
from pathlib import Path

from stepbot.chat import Conversation
from stepbot.cli.terminal import read_once_question, run_interactive, run_once
from stepbot.config import DEFAULT_PROFILE, ConfigError, configure, model_config_names
from stepbot.credentials import CredentialError, DB_PASSWORD_SETTING, list_credentials, save_credential
from stepbot.knowledge.graph import GraphStore
from stepbot.knowledge.memory import MemoryStore
from stepbot.knowledge.retrieval.index import DocumentIndex
from stepbot.model import ModelClient, ModelError
from stepbot.session import SessionError, SessionStore
from stepbot.tools import ToolRegistry, workspace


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


def main() -> int:
    """准备所需资源，然后进入用户选择的启动模式。"""
    args = _parse_args()
    if args.credentials:
        return _run_credentials(args.credentials, args.profile)
    if args.configure:
        return _run_configuration(args.profile)
    if args.browser:
        from stepbot.browser.browser_demo import run_browser_demo

        return run_browser_demo(args.browser)
    if args.transcribe is not None:
        from stepbot.audio import DEFAULT_MODEL_DIR, run_transcription

        return run_transcription(args.transcribe, args.audio_model or DEFAULT_MODEL_DIR)

    question: str | None = args.once
    if question is not None:
        try:
            question = read_once_question(question)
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
        return run_once(conversation, question, tools_enabled=tools.enabled)
    if args.tui:
        from stepbot.cli.tui import ChatApp

        ChatApp(conversation, args.profile).run()
        return 0
    return run_interactive(conversation, resumed=args.resume is not None)


if __name__ == "__main__":
    raise SystemExit(main())
