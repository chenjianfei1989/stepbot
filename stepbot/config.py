"""从环境变量和 .env 加载配置，并提供终端配置向导。"""

import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from .credentials import CredentialError, DB_PASSWORD_SETTING, is_credential_name, load_credential
from .paths import DATA_DIR

ENV_FILE = DATA_DIR / ".env"
DEFAULT_PROFILE = "default"
CALCULATOR_SETTING = "STEPBOT_TOOL_CALCULATOR"
DATETIME_SETTING = "STEPBOT_TOOL_DATETIME"
WEATHER_SETTING = "STEPBOT_TOOL_WEATHER"
WEB_SETTING = "STEPBOT_TOOL_WEB"
WAIT_SETTING = "STEPBOT_TOOL_WAIT"
READ_FILE_SETTING = "STEPBOT_TOOL_READ_FILE"
SEARCH_FILES_SETTING = "STEPBOT_TOOL_SEARCH_FILES"
WRITE_FILE_SETTING = "STEPBOT_TOOL_WRITE_FILE"
MANAGE_FILES_SETTING = "STEPBOT_TOOL_MANAGE_FILES"
PATCH_FILE_SETTING = "STEPBOT_TOOL_PATCH_FILE"
HELP_TOOLS_SETTING = "STEPBOT_TOOL_HELP"
SHELL_SETTING = "STEPBOT_TOOL_SHELL"
PYTHON_SETTING = "STEPBOT_TOOL_PYTHON"
TOOL_SCRIPT_SETTING = "STEPBOT_TOOL_SCRIPT"
DELEGATION_SETTING = "STEPBOT_TOOL_DELEGATION"
LOCAL_MCP_SETTING = "STEPBOT_TOOL_MCP_LOCAL"
REMOTE_MCP_SETTING = "STEPBOT_TOOL_MCP_REMOTE"
REMOTE_MCP_URL_SETTING = "STEPBOT_MCP_REMOTE_URL"
REMOTE_MCP_TOKEN_SETTING = "STEPBOT_MCP_REMOTE_TOKEN"
PYTHON_EXTENSIONS_SETTING = "STEPBOT_PYTHON_EXTENSIONS"
WAIT_MAX_SETTING = "STEPBOT_TOOL_WAIT_MAX_SECONDS"
TOOL_SWITCHES = (
    CALCULATOR_SETTING, DATETIME_SETTING, WAIT_SETTING, READ_FILE_SETTING,
    SEARCH_FILES_SETTING, WRITE_FILE_SETTING, MANAGE_FILES_SETTING, PATCH_FILE_SETTING,
    HELP_TOOLS_SETTING, SHELL_SETTING, PYTHON_SETTING, TOOL_SCRIPT_SETTING, WEATHER_SETTING, WEB_SETTING,
    LOCAL_MCP_SETTING, REMOTE_MCP_SETTING, DELEGATION_SETTING,
)
TOOL_DEFAULTS = dict.fromkeys(TOOL_SWITCHES, "false") | {WAIT_MAX_SETTING: "10", PYTHON_EXTENSIONS_SETTING: ""}
DB_DEFAULTS = {
    "STEPBOT_DB_HOST": "127.0.0.1",
    "STEPBOT_DB_PORT": "3306",
    "STEPBOT_DB_NAME": "stepbot",
    "STEPBOT_DB_USER": "",
    DB_PASSWORD_SETTING: "",
}


class ConfigError(Exception):
    """可在终端显示的配置错误。"""


def model_config_names(profile: str) -> tuple[str, str, str]:
    """根据配置名称返回模型的 API 地址、模型 ID 和密钥对应的三个键名。"""
    if profile.lower() == DEFAULT_PROFILE:
        prefix = "STEPBOT_"
    elif re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", profile) is None:
        raise ConfigError("模型配置名称须以英文字母开头，仅包含英文字母、数字和下划线。")
    else:
        prefix = f"STEPBOT_PROFILE_{profile.upper()}_"
    return f"{prefix}API_BASE", f"{prefix}MODEL", f"{prefix}API_KEY"


def _read_env_file() -> str | None:
    """读取配置目录的 .env，文件尚未创建时返回 None。"""
    try:
        return ENV_FILE.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeError):
        raise ConfigError("无法读取 .env，请检查配置目录的权限和文件的 UTF-8 编码。") from None


def _parse_settings(text: str, defaults: dict[str, str]) -> dict[str, str]:
    """从 .env 文本提取程序认识的配置项，缺项沿用传入的默认值。"""
    settings = defaults.copy()
    for line in text.splitlines():
        # 只按第一个等号拆分配置项，保留配置值中可能包含的等号。
        name, separator, value = line.partition("=")
        name = name.strip()
        if separator and name in settings:
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            settings[name] = value
    return settings


def read_settings(defaults: dict[str, str]) -> dict[str, str]:
    """依次读取进程环境变量、加密凭据库、配置目录的 .env 和默认值。"""
    settings = {}
    for name in defaults:
        if name in os.environ:
            settings[name] = os.environ[name]
        elif is_credential_name(name):
            try:
                credential = load_credential(name)
            except CredentialError as error:
                raise ConfigError(str(error)) from None
            if credential is not None:
                settings[name] = credential
    missing = {name: value for name, value in defaults.items() if name not in settings}
    if missing:
        settings.update(_parse_settings(_read_env_file() or "", missing))
    return {name: settings[name] for name in defaults}


def validate_api_base(value: str, name: str) -> None:
    """检查模型服务基础地址的格式。"""
    try:
        url = urlsplit(value)
        if (
            url.scheme in ("http", "https")
            and url.hostname
            and url.username is None
            and not url.query
            and not url.fragment
            and not any(character.isspace() for character in value)
            and (url.port is None or 1 <= url.port <= 65535)
        ):
            return
    except ValueError:
        pass
    raise ConfigError(f"{name} 必须是有效的 HTTP(S) API 基础地址。")


def parse_db_port(value: str) -> int:
    """解析 MySQL 连接端口。"""
    try:
        port = int(value)
    except ValueError:
        port = 0
    if not 1 <= port <= 65535:
        raise ConfigError("STEPBOT_DB_PORT 必须是 1 到 65535 之间的端口。")
    return port


def parse_tool_permission(name: str, value: str) -> str:
    """解析工具权限，并将旧配置 true 和 false 映射到 allow 和 deny。"""
    permission = value.strip().lower()
    permission = {"true": "allow", "false": "deny"}.get(permission, permission)
    if permission not in ("allow", "deny", "ask"):
        raise ConfigError(f"{name} 必须是 allow、deny 或 ask（也支持 true 和 false）。")
    return permission


def parse_wait_limit(value: str) -> int:
    """把等待上限转换成 1 到 60 之间的整数秒。"""
    try:
        seconds = int(value)
    except ValueError:
        seconds = 0
    if not 1 <= seconds <= 60:
        raise ConfigError(f"{WAIT_MAX_SETTING} 必须是 1 到 60 之间的整数秒。")
    return seconds


def _save_settings(original: str | None, updates: dict[str, str]) -> None:
    """只更新向导提交的配置项，再用同目录的临时文件替换 .env。"""
    pending = updates.copy()
    lines = []
    for line in (original or "").splitlines():
        name, separator, _ = line.partition("=")
        name = name.strip()
        if separator and name in updates:
            if name in pending:
                lines.append(f"{name}={pending.pop(name)}")
            continue
        lines.append(line)
    lines.extend(f"{name}={value}" for name, value in pending.items())

    temporary_path = None
    try:
        ENV_FILE.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=ENV_FILE.parent,
            prefix=".env.stepbot-",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write("\n".join(lines) + "\n")
        # 用户填写配置期间，其他程序可能改过 .env。替换前再读取一次。
        if _read_env_file() != original:
            raise ConfigError(".env 在配置期间已被修改，请重新运行配置向导。")
        temporary_path.replace(ENV_FILE)
    except OSError:
        raise ConfigError("无法保存 .env，请检查配置目录的写入权限。") from None
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def configure(profile: str = DEFAULT_PROFILE) -> None:
    """逐项询问配置，全部通过校验后写入配置目录的 .env。"""
    base_name, model_name, _ = model_config_names(profile)
    is_default = profile.lower() == DEFAULT_PROFILE
    fields = {
        base_name: "模型 API 基础地址",
        model_name: "模型 ID",
    }
    if is_default:
        fields.update(
            {
                "STEPBOT_DB_HOST": "MySQL 地址",
                "STEPBOT_DB_PORT": "MySQL 端口",
                "STEPBOT_DB_NAME": "MySQL 数据库名",
                "STEPBOT_DB_USER": "MySQL 用户名",
                CALCULATOR_SETTING: "计算器权限",
                DATETIME_SETTING: "日期时间工具权限",
                WEATHER_SETTING: "城市天气查询权限",
                WEB_SETTING: "公开网页读取权限",
                WAIT_SETTING: "等待工具权限",
                WAIT_MAX_SETTING: "每次等待上限（1 到 60 秒）",
                READ_FILE_SETTING: "工作区文本读取权限",
                SEARCH_FILES_SETTING: "工作区文件列表和搜索权限",
                WRITE_FILE_SETTING: "工作区文本写入权限",
                MANAGE_FILES_SETTING: "工作区文件管理权限",
                PATCH_FILE_SETTING: "工作区补丁编辑权限",
                HELP_TOOLS_SETTING: "查询运行设置和帮助文档的权限",
                SHELL_SETTING: "运行测试命令的权限",
                PYTHON_SETTING: "Python 运行环境与代码执行权限",
                TOOL_SCRIPT_SETTING: "组合工具脚本权限",
                LOCAL_MCP_SETTING: "本地 MCP 演示工具权限",
                REMOTE_MCP_SETTING: "远程 MCP 工具权限（服务地址和令牌在 .env 中设置）",
            }
        )
    original = _read_env_file()
    defaults = (
        dict.fromkeys((base_name, model_name), "")
        | DB_DEFAULTS
        | TOOL_DEFAULTS
    )
    current = _parse_settings(original or "", defaults)
    updates = {}
    print("StepBot 配置向导。直接回车保留当前值或默认值。")
    if is_default:
        print("工具权限：allow 允许，deny 禁用，ask 每次确认。修改文件和运行代码始终需要确认。")
    for name, label in fields.items():
        previous = current[name]
        hint = f" [{previous}]" if previous else ""
        value = input(f"{label}{hint}：").strip() or previous
        if not value.strip():
            raise ConfigError(f"请填写{label}。")
        if name == base_name:
            validate_api_base(value, name)
        if name == "STEPBOT_DB_PORT":
            parse_db_port(value)
        if name in TOOL_SWITCHES:
            value = parse_tool_permission(name, value)
        if name == WAIT_MAX_SETTING:
            value = str(parse_wait_limit(value))
        updates[name] = value

    _save_settings(original, updates)
    print("已保存配置目录的 .env。")
    if os.name == "nt":
        print("可用 --credentials set-model 录入模型密钥，用 --credentials set-db 录入数据库密码。")
    else:
        print("可在进程环境或 .env 中设置模型密钥和数据库密码。")
    if any(name in os.environ for name in updates):
        print("当前进程中已设置的同名环境变量仍优先于 .env。")
