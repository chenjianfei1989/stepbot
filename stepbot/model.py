"""通过兼容 Chat Completions 的接口请求模型回复。"""

import json
from collections.abc import Callable, Generator, Iterable, Iterator
from http.client import HTTPException
from typing import Literal, TypedDict
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .config import DEFAULT_PROFILE, ConfigError, model_config_names, read_settings, validate_api_base

REQUEST_TIMEOUT = 30


class ChatMessage(TypedDict):
    """对话消息的角色和文本内容。"""

    role: Literal["user", "assistant"]
    content: str


class ModelError(Exception):
    """模型配置或请求失败时可显示给用户的错误。"""


def _event_data(
    lines: Iterable[bytes], check_cancelled: Callable[[], None] | None
) -> Iterator[str]:
    """按空行分隔 SSE 事件，合并事件中的 data 字段。"""
    fields: list[str] = []
    for index, raw_line in enumerate(lines):
        if check_cancelled is not None:
            check_cancelled()
        line = raw_line.decode("utf-8-sig" if index == 0 else "utf-8").rstrip("\r\n")
        if not line:
            if fields:
                yield "\n".join(fields)
                fields.clear()
        elif line.startswith("data:"):
            fields.append(line[5:].removeprefix(" "))


def _stream_content(
    lines: Iterable[bytes], check_cancelled: Callable[[], None] | None
) -> Iterator[str]:
    """逐段返回回复文本，缺少结束标记时报告中断。"""
    finished = False
    for data in _event_data(lines, check_cancelled):
        if data == "[DONE]":
            return
        event = json.loads(data)
        if "error" in event:
            raise ModelError("模型服务在生成回复时返回错误。")
        choices = event["choices"]
        if not choices:
            continue
        choice = choices[0]
        content = choice["delta"].get("content")
        if content is not None and not isinstance(content, str):
            raise ModelError("模型服务返回了无法识别的文本片段。")
        if content:
            yield content
        finished = finished or bool(choice.get("finish_reason"))
    if not finished:
        raise ModelError("模型回复在完成前中断，本轮对话未保存。")


class ModelClient:
    """负责模型请求和纯文本回复的解析。"""

    def __init__(self, base_url: str, model: str, api_key: str) -> None:
        self._url = f"{base_url.rstrip('/')}/chat/completions"
        self._model = model
        self._api_key = api_key

    @classmethod
    def from_env(cls, profile: str = DEFAULT_PROFILE) -> "ModelClient":
        """加载指定模型配置，进程环境变量优先于项目 .env。"""
        try:
            base_name, model_name, key_name = model_config_names(profile)
            settings = read_settings(dict.fromkeys((base_name, model_name, key_name), ""))
        except ConfigError as error:
            raise ModelError(str(error)) from None
        values = {name: value.strip() for name, value in settings.items()}
        missing = [name for name, value in values.items() if not value]
        if missing:
            raise ModelError(f"请在项目根目录的 .env 或环境变量中设置：{', '.join(missing)}。")

        base_url = values[base_name]
        try:
            validate_api_base(base_url, base_name)
        except ConfigError as error:
            raise ModelError(str(error)) from None

        return cls(base_url, values[model_name], values[key_name])

    def stream_reply(
        self, messages: list[ChatMessage], *, check_cancelled: Callable[[], None] | None = None
    ) -> Generator[str, None, None]:
        """发送本次会话的消息，并逐段返回模型回复。"""
        body = {"model": self._model, "messages": messages, "stream": True}
        request = Request(
            self._url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "text/event-stream"},
            method="POST",
        )
        request.add_unredirected_header("Authorization", f"Bearer {self._api_key}")

        if check_cancelled is not None:
            check_cancelled()
        try:
            with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
                if response.headers.get_content_type() != "application/json":
                    yield from _stream_content(response, check_cancelled)
                    return
                payload = json.load(response)
                if "error" in payload:
                    raise ModelError("模型服务在生成回复时返回错误。")
                content = payload["choices"][0]["message"]["content"]
                if not isinstance(content, str):
                    raise ModelError("模型服务没有返回文本回复。")
                yield content
        except HTTPError as error:
            error.close()
            raise ModelError(f"模型服务返回 HTTP {error.code}。") from None
        except TimeoutError:
            raise ModelError("模型请求超时，请稍后重试。") from None
        except URLError as error:
            if isinstance(error.reason, TimeoutError):
                raise ModelError("模型请求超时，请稍后重试。") from None
            raise ModelError("无法连接模型服务，请检查服务地址和网络。") from None
        except (OSError, HTTPException):
            raise ModelError("模型请求失败，请检查服务地址、凭据和网络。") from None
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise ModelError("模型服务返回了无法识别的数据。") from None
