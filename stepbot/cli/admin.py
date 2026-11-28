"""运行配置向导和凭据管理命令。"""

import sys
import warnings
from getpass import GetPassWarning, getpass

from ..config import ConfigError, configure, model_config_names
from ..credentials import CredentialError, DB_PASSWORD_SETTING, list_credentials, save_credential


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


def run_credentials(action: str, profile: str) -> int:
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


def run_configuration(profile: str) -> int:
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
