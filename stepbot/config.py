"""读取进程环境变量与项目根目录的 .env。"""

import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
MODEL_DEFAULTS = dict.fromkeys(("STEPBOT_API_BASE", "STEPBOT_MODEL", "STEPBOT_API_KEY"), "")
DB_DEFAULTS = {
    "STEPBOT_DB_HOST": "127.0.0.1",
    "STEPBOT_DB_PORT": "3306",
    "STEPBOT_DB_NAME": "stepbot",
    "STEPBOT_DB_USER": "",
    "STEPBOT_DB_PASSWORD": "",
}


class ConfigError(Exception):
    """可在终端显示的配置错误。"""


def _read_env_file() -> str | None:
    """读取本地配置文件，首次配置时允许文件不存在。"""
    try:
        return ENV_FILE.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeError):
        raise ConfigError("无法读取项目根目录的 .env，请检查权限和 UTF-8 编码。") from None


def _parse_settings(text: str, defaults: dict[str, str]) -> dict[str, str]:
    """读取已知配置项，保留未设置项目的默认值。"""
    settings = defaults.copy()
    for line in text.splitlines():
        name, separator, value = line.partition("=")
        name = name.strip()
        if separator and name in settings:
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            settings[name] = value
    return settings


def read_settings(defaults: dict[str, str]) -> dict[str, str]:
    """按进程环境变量、项目 .env、默认值的顺序读取配置。"""
    if all(name in os.environ for name in defaults):
        return {name: os.environ[name] for name in defaults}
    settings = _parse_settings(_read_env_file() or "", defaults)
    return {
        name: os.environ.get(name, value) for name, value in settings.items()
    }


def validate_api_base(value: str) -> None:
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
    raise ConfigError("STEPBOT_API_BASE 必须是有效的 HTTP(S) API 基础地址。")


def parse_db_port(value: str) -> int:
    """解析 MySQL 连接端口。"""
    try:
        port = int(value)
    except ValueError:
        port = 0
    if not 1 <= port <= 65535:
        raise ConfigError("STEPBOT_DB_PORT 必须是 1 到 65535 之间的端口。")
    return port


def _save_settings(original: str | None, updates: dict[str, str]) -> None:
    """更新指定配置项，保留已有凭据、注释与其余配置。"""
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
        if _read_env_file() != original:
            raise ConfigError(".env 在配置期间已被修改，请重新运行配置向导。")
        temporary_path.replace(ENV_FILE)
    except OSError:
        raise ConfigError("无法保存项目根目录的 .env，请检查文件权限。") from None
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def configure() -> None:
    """从终端创建或更新项目的 .env。"""
    fields = {
        "STEPBOT_API_BASE": "模型 API 基础地址",
        "STEPBOT_MODEL": "模型 ID",
        "STEPBOT_DB_HOST": "MySQL 地址",
        "STEPBOT_DB_PORT": "MySQL 端口",
        "STEPBOT_DB_NAME": "MySQL 数据库名",
        "STEPBOT_DB_USER": "MySQL 用户名",
    }
    original = _read_env_file()
    current = _parse_settings(original or "", MODEL_DEFAULTS | DB_DEFAULTS)
    updates = {}
    print("StepBot 配置向导。直接回车保留当前值或默认值。")
    for name, label in fields.items():
        previous = current[name]
        hint = f" [{previous}]" if previous else ""
        value = input(f"{label}{hint}：").strip() or previous
        if not value.strip():
            raise ConfigError(f"请填写{label}。")
        if name == "STEPBOT_API_BASE":
            validate_api_base(value)
        if name == "STEPBOT_DB_PORT":
            parse_db_port(value)
        updates[name] = value

    if original is None:
        updates["STEPBOT_API_KEY"] = ""
        updates["STEPBOT_DB_PASSWORD"] = ""
    _save_settings(original, updates)
    print("已保存项目根目录的 .env。模型密钥和数据库密码可在该文件中填写。")
    if any(name in os.environ for name in updates):
        print("当前进程中已设置的同名环境变量仍优先于 .env。")
