"""通过兼容 Chat Completions 的接口发送消息，读取回复文本和工具调用。"""

import json
import re
from collections.abc import Callable, Generator, Iterable, Iterator
from contextlib import closing
from dataclasses import dataclass, field
from http.client import HTTPException
from typing import Literal, TypedDict
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .config import DEFAULT_PROFILE, ConfigError, model_config_names, read_settings, validate_api_base
from .logs.model_request_log import log_model_request
from .logs.runtime_log import log_operation

REQUEST_TIMEOUT = 30


class ChatMessage(TypedDict):
    """标注用户或助手消息的 role 和 content 字段。"""

    role: Literal["user", "assistant"]
    content: str


class SystemMessage(TypedDict):
    """程序发送给模型的行为说明。"""

    role: Literal["system"]
    content: str


class ToolFunction(TypedDict):
    """记录模型想调用的函数名和待解析的 JSON 参数字符串。"""

    name: str
    arguments: str


class ToolCall(TypedDict):
    """模型发起的一次完整工具调用。"""

    id: str
    type: Literal["function"]
    function: ToolFunction


class AssistantToolMessage(TypedDict):
    """保留模型原先提出的工具调用，供后续请求和工具结果一起发送。"""

    role: Literal["assistant"]
    content: str | None
    tool_calls: list[ToolCall]


class ToolResultMessage(TypedDict):
    """用原工具调用 ID 标记这条执行结果。"""

    role: Literal["tool"]
    tool_call_id: str
    content: str


ModelMessage = SystemMessage | ChatMessage | AssistantToolMessage | ToolResultMessage


class ModelError(Exception):
    """模型配置或请求失败时可显示给用户的错误。"""


def read_model_reply(
    model: "ModelClient",
    messages: list[ModelMessage],
    *,
    tools: list[dict[str, object]],
    allow_tools: bool,
    check_cancelled: Callable[[], None] | None = None,
    on_chunk: Callable[[str], None] | None = None,
) -> tuple[str, list[ToolCall]]:
    """读取一次模型响应，返回拼好的文本与完整工具调用列表。"""
    if check_cancelled is not None:
        check_cancelled()
    parts: list[str] = []
    calls: list[ToolCall] = []
    with closing(model.stream_reply(
        messages, check_cancelled=check_cancelled, tools=tools, allow_tools=allow_tools,
    )) as stream:
        for item in stream:
            if check_cancelled is not None:
                check_cancelled()
            if isinstance(item, str):
                if item:
                    parts.append(item)
                    if on_chunk is not None:
                        on_chunk(item)
            else:
                calls.append(item)
    if len({call["id"] for call in calls}) != len(calls):
        raise ModelError("模型服务返回了重复的工具调用 ID。")
    return "".join(parts), calls


def _event_data(
    lines: Iterable[bytes], check_cancelled: Callable[[], None] | None
) -> Iterator[str]:
    """逐行读服务器发送的事件，遇到空行时合并本事件的 data 内容。"""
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


def _tool_call(call_id: str, name: str, arguments: str) -> ToolCall:
    """检查工具名与参数类型，构造模型返回的统一工具调用结构。"""
    if not isinstance(call_id, str) or not call_id or not isinstance(name, str) or not name:
        raise ModelError("模型服务返回了不完整的工具调用。")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name):
        raise ModelError("模型服务返回了无效的工具名称。")
    if not isinstance(arguments, str):
        raise ModelError("模型服务返回了无法识别的工具参数。")
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": arguments}}


@dataclass
class ToolCallParts:
    """暂存同一次工具调用的 ID、函数名和分批到达的参数。"""

    call_id: str = ""
    name: str = ""
    arguments: list[str] = field(default_factory=list)


def _stream_content(
    lines: Iterable[bytes], check_cancelled: Callable[[], None] | None
) -> Iterator[str | ToolCall]:
    """收到文本就逐段给调用方，流结束后再给出拼好的工具调用。"""
    finished = False
    finish_reason = None
    calls: dict[int, ToolCallParts] = {}
    for data in _event_data(lines, check_cancelled):
        if data == "[DONE]":
            finished = True
            break
        event = json.loads(data)
        if "error" in event:
            raise ModelError("模型服务在生成回复时返回错误。")
        choices = event["choices"]
        if not choices:
            continue
        choice = choices[0]
        delta = choice["delta"]
        content = delta.get("content")
        if content is not None and not isinstance(content, str):
            raise ModelError("模型服务返回了无法识别的文本片段。")
        if content:
            yield content
        # 不同工具的参数片段可能交错到达，按 index 分别收集。
        for call in delta.get("tool_calls") or ():
            index = call["index"]
            if type(index) is not int or index < 0:
                raise ModelError("模型服务返回了无效的工具调用索引。")
            parts = calls.setdefault(index, ToolCallParts())
            parts.call_id = call.get("id") or parts.call_id
            function = call.get("function") or {}
            parts.name = function.get("name") or parts.name
            if function.get("arguments") is not None:
                parts.arguments.append(function["arguments"])
        finish_reason = choice.get("finish_reason") or finish_reason
        finished = finished or bool(finish_reason)
    if not finished:
        raise ModelError("模型回复在完成前中断，本轮对话未保存。")
    if calls or finish_reason == "tool_calls":
        if not calls or finish_reason in ("length", "content_filter"):
            raise ModelError("模型服务在工具调用完整前停止了生成。")
        for _, parts in sorted(calls.items()):
            yield _tool_call(parts.call_id, parts.name, "".join(parts.arguments))


class ModelClient:
    """构造模型请求，解析模型返回的文本与工具调用。"""

    def __init__(self, base_url: str, model: str, api_key: str) -> None:
        """保存模型标识、接口地址和发起请求所需的密钥。"""
        self._url = f"{base_url.rstrip('/')}/chat/completions"
        self._model = model
        self._api_key = api_key

    @classmethod
    def from_env(cls, profile: str = DEFAULT_PROFILE) -> "ModelClient":
        """加载指定模型的配置，并按配置优先级读取 API 密钥。"""
        try:
            base_name, model_name, key_name = model_config_names(profile)
            settings = read_settings(dict.fromkeys((base_name, model_name, key_name), ""))
        except ConfigError as error:
            raise ModelError(str(error)) from None
        values = {name: value.strip() for name, value in settings.items()}
        missing = [name for name, value in values.items() if not value]
        if missing:
            hint = " Windows 上也可用 --credentials set-model 录入密钥。" if key_name in missing else ""
            raise ModelError(f"缺少配置：{', '.join(missing)}。请检查环境变量和项目 .env。{hint}")

        base_url = values[base_name]
        try:
            validate_api_base(base_url, base_name)
        except ConfigError as error:
            raise ModelError(str(error)) from None

        return cls(base_url, values[model_name], values[key_name])

    def stream_reply(
        self,
        messages: list[ModelMessage],
        *,
        check_cancelled: Callable[[], None] | None = None,
        tools: list[dict[str, object]] | None = None,
        allow_tools: bool = True,
    ) -> Generator[str | ToolCall, None, None]:
        """把当前消息列表发给模型，依次返回文本片段或完整工具调用。"""
        with log_operation("model_request"):
            yield from self._stream_reply(
                messages, check_cancelled=check_cancelled, tools=tools, allow_tools=allow_tools,
            )

    def _stream_reply(
        self,
        messages: list[ModelMessage],
        *,
        check_cancelled: Callable[[], None] | None,
        tools: list[dict[str, object]] | None,
        allow_tools: bool,
    ) -> Generator[str | ToolCall, None, None]:
        """发送对话请求，逐段解析文本与工具调用，并统一报告接口错误。"""
        body = {"model": self._model, "messages": messages, "stream": True}
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto" if allow_tools else "none"
            if allow_tools:
                body["parallel_tool_calls"] = False
        request = Request(
            self._url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "text/event-stream"},
            method="POST",
        )
        request.add_unredirected_header("Authorization", f"Bearer {self._api_key}")

        if check_cancelled is not None:
            check_cancelled()
        log_model_request(body)
        try:
            with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
                if response.headers.get_content_type() != "application/json":
                    yield from _stream_content(response, check_cancelled)
                    return
                payload = json.load(response)
                if "error" in payload:
                    raise ModelError("模型服务在生成回复时返回错误。")
                choice = payload["choices"][0]
                message = choice["message"]
                content = message.get("content")
                if content is not None and not isinstance(content, str):
                    raise ModelError("模型服务没有返回文本回复。")
                if content:
                    yield content
                calls = message.get("tool_calls") or []
                if calls or choice.get("finish_reason") == "tool_calls":
                    if not calls or choice.get("finish_reason") in ("length", "content_filter"):
                        raise ModelError("模型服务返回了不完整的工具调用。")
                    for call in calls:
                        yield _tool_call(call["id"], call["function"]["name"], call["function"]["arguments"])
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
