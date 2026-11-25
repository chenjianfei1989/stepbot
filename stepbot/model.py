"""通过兼容 Chat Completions 的接口请求模型回复。"""

import json
from http.client import HTTPException
from typing import Literal, TypedDict
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from .config import ConfigError, read_settings

REQUEST_TIMEOUT = 30
CONFIG_NAMES = ("STEPBOT_API_BASE", "STEPBOT_MODEL", "STEPBOT_API_KEY")


class ChatMessage(TypedDict):
    """对话消息的角色和文本内容。"""

    role: Literal["user", "assistant"]
    content: str


class ModelError(Exception):
    """模型配置或请求失败时可显示给用户的错误。"""


class ModelClient:
    """负责模型请求和纯文本回复的解析。"""

    def __init__(self, base_url: str, model: str, api_key: str) -> None:
        self._url = f"{base_url.rstrip('/')}/chat/completions"
        self._model = model
        self._api_key = api_key

    @classmethod
    def from_env(cls) -> "ModelClient":
        """加载模型配置，进程环境变量优先于项目 .env。"""
        try:
            settings = read_settings(dict.fromkeys(CONFIG_NAMES, ""))
        except ConfigError as error:
            raise ModelError(str(error)) from None
        values = {name: value.strip() for name, value in settings.items()}
        missing = [name for name, value in values.items() if not value]
        if missing:
            raise ModelError(f"请在项目根目录的 .env 或环境变量中设置：{', '.join(missing)}。")

        base_url = values["STEPBOT_API_BASE"]
        try:
            url = urlsplit(base_url)
            if (
                url.scheme not in ("https", "http")
                or not url.hostname
                or url.username is not None
                or url.query
                or url.fragment
            ):
                raise ValueError
        except ValueError:
            raise ModelError("STEPBOT_API_BASE 必须是有效的 HTTP(S) API 基础地址。") from None

        return cls(base_url, values["STEPBOT_MODEL"], values["STEPBOT_API_KEY"])

    def reply(self, messages: list[ChatMessage]) -> str:
        """发送本次会话的消息并返回模型回复。"""
        body = {"model": self._model, "messages": messages}
        request = Request(
            self._url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        request.add_unredirected_header("Authorization", f"Bearer {self._api_key}")

        try:
            with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
                raw_reply = response.read()
        except HTTPError as error:
            error.close()
            raise ModelError(f"模型服务返回 HTTP {error.code}。") from None
        except TimeoutError:
            raise ModelError("模型请求超时，请稍后重试。") from None
        except URLError as error:
            if isinstance(error.reason, TimeoutError):
                raise ModelError("模型请求超时，请稍后重试。") from None
            raise ModelError("无法连接模型服务，请检查服务地址和网络。") from None
        except (OSError, HTTPException, ValueError):
            raise ModelError("模型请求失败，请检查服务地址、凭据和网络。") from None

        try:
            content = json.loads(raw_reply)["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            raise ModelError("模型服务返回了无法识别的数据。") from None
        if not isinstance(content, str) or not content.strip():
            raise ModelError("模型服务没有返回文本回复。")
        return content
