"""读取进程环境变量与项目根目录的 .env。"""

import os
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


class ConfigError(Exception):
    """可在终端显示的配置错误。"""


def read_settings(defaults: dict[str, str]) -> dict[str, str]:
    """按进程环境变量、项目 .env、默认值的顺序读取配置。"""
    local_settings = {}
    if any(name not in os.environ for name in defaults):
        try:
            lines = ENV_FILE.read_text(encoding="utf-8-sig").splitlines()
        except FileNotFoundError:
            lines = []
        except (OSError, UnicodeError):
            raise ConfigError("无法读取项目根目录的 .env，请检查权限和 UTF-8 编码。") from None

        for line in lines:
            name, separator, value = line.partition("=")
            name = name.strip()
            if separator and name in defaults:
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                    value = value[1:-1]
                local_settings[name] = value

    return {
        name: os.environ.get(name, local_settings.get(name, default))
        for name, default in defaults.items()
    }
