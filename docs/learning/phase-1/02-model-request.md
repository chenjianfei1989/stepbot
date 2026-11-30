# 第 02 节 接入一个模型服务

读懂一条终端问题如何变成 HTTP 请求，并识别配置错误与模型服务错误。

## 跟做路线

1. **开跑前**　先会读第 01 节的普通输入分支。本节替身练习无需账号，真实问答需要模型和 MySQL。
2. **读源码时**　在 `ModelClient._stream_reply()` 中跟踪 `body → Request → urlopen`，只看方法、URL 与请求体。
3. **学完后**　能说出 `model`、`messages` 如何进入请求，并指出缺少配置时在哪一步停止。

## 本节讲解内容

- `ModelClient.from_env()` 是带 `@classmethod` 的具名构造入口，接收类自身 `cls`，可以对照 Java 的静态工厂方法。
- 配置依次取进程环境变量、项目 `.env`、默认值。基础地址、模型 ID 和密钥各有用途。客户端会在基础地址后拼接 `/chat/completions`。
- 模型消息是可以序列化为 JSON 的字典和列表。`ModelError` 把 HTTP、超时和配置失败变成终端可读的提示。

## 功能是怎么跑起来的

终端把输入包装成消息，`ModelClient` 选定基础地址、模型 ID 和密钥，再把消息序列化为 UTF-8 JSON。模型服务收到 HTTP POST 后返回数据，客户端把返回值交给会话层。当前版本可接收流式片段，单轮请求的关键数据仍是 `model` 和 `messages`。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | read_settings()，看配置覆盖顺序 | [config.py](../../../stepbot/config.py) |
| 2 | ModelClient.from_env() 和 _stream_reply()，看客户端怎样准备并发送请求 | [model.py](../../../stepbot/model.py) |
| 3 | main()，看模型或配置错误怎样回到终端 | [app.py](../../../stepbot/cli/app.py) |

## 核心代码逐段讲解

### 1. 从配置创建模型客户端

当前源码 [model.py](../../../stepbot/model.py)

```python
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
```

`model_config_names()` 返回三项配置名。客户端用它们读取值、检测缺项、验证地址，再调用 `cls(...)` 创建实例。如果配置出错，请求还没发出去。

### 2. 构造 HTTP 请求

当前源码 [model.py](../../../stepbot/model.py)

```python
request = Request(
    self._url,
    data=json.dumps(body).encode("utf-8"),
    headers={"Content-Type": "application/json", "Accept": "text/event-stream"},
    method="POST",
)
# 重定向时不把这一请求的模型密钥转发到新地址。
request.add_unredirected_header("Authorization", f"Bearer {self._api_key}")
```

`json.dumps()` 返回字符串，`encode("utf-8")` 生成提交给 HTTP 请求的字节。请求方法是 POST，Authorization 头用来认证。`Accept` 告诉服务端客户端希望读到流式事件。

## Python 语法专题

### 类方法和具名创建入口

`@classmethod` 把类对象传给第一个参数 `cls`。你可以用 Java 静态工厂 `fromEnv()` 类比调用入口。Python 这里写 `cls(...)`，调用从哪个类进入就可以构造哪个类的实例。

### 字符串、字节和 JSON

`str` 表示字符，`bytes` 表示字节。这个边界类似 Java 用 `getBytes(StandardCharsets.UTF_8)`。`dict` 在内存表示字段，转成 JSON 才是网络请求使用的数据格式。

### 异常转换

`raise ModelError(...) from None` 把底层异常整理成项目异常，并抑制原异常链在默认回溯中的显示。调用方可以统一捕获 `ModelError` 来展示面向用户的提示。

## 最小可运行示例

在项目根目录把下面代码保存为 `demo_02.py`，运行 `uv run python -B demo_02.py`。测试替身用固定响应代替 `urlopen()`，调用的仍是项目里的 `ModelClient`。这里的 `example.invalid` 和 `test-key` 都是演示值。

```python
import io
import json
from http.client import HTTPMessage
from unittest.mock import patch

from stepbot.model import ModelClient

messages = [{"role": "user", "content": "你好"}]
client = ModelClient("https://example.invalid/v1", "demo-model", "test-key")
response = io.BytesIO(b'{"choices":[{"message":{"content":"TEST-OK"}}]}')
response.headers = HTTPMessage()
response.headers["Content-Type"] = "application/json"

with (
    patch("stepbot.model.urlopen", return_value=response) as send,
    patch("stepbot.model.log_model_request"),
    patch("stepbot.logs.runtime_log._write"),
):
    reply = "".join(client.stream_reply(messages))

request = send.call_args.args[0]
body = json.loads(request.data)
print(request.get_method(), request.full_url)
print(body["model"], body["messages"][0]["role"], body["messages"][0]["content"])
print(reply)
```

```text
POST https://example.invalid/v1/chat/completions
demo-model user 你好
TEST-OK
```

第一行来自真正构造的 `Request`。第二行是请求体里选出的三个字段，第三行来自固定响应。把 `你好` 改成 `第二次练习`，再跑一次，预期只有第二行的消息内容改变。

## StepBot 动手练习与参考答案

1. 在 [model.py](../../../stepbot/model.py) 中找到 `ModelClient._stream_reply()`。在 `urlopen()` 那行设置断点，用 IDE 调试 `demo_02.py`，分别查看 `body` 和 `request.data`。前者是字典，后者是经过 JSON 序列化并编码后的字节。
2. 在同一方法中找到 JSON 响应的读取位置，沿 `choices[0].message.content` 找到 `TEST-OK` 的来源。流式响应的拆解留到第 06 节。
3. 配好模型和 MySQL 后，在 PowerShell 运行 `uv run python main.py --once "请只回复 TEST-OK"`。实际文本由服务生成，可以对照终端是否收到回复。缺配置时，先在 `from_env()` 核对缺失项；HTTP 错误发生在进入请求发送之后。

**参考答案**　`model` 指定哪个模型，`messages` 装入本次对话。`from_env()` 能在发请求前发现缺项。`stream_reply()` 包裹运行日志并调用 `_stream_reply()`，请求体、发送和响应解析都在后者。

[上一课](../phase-1/01-cli-loop.md) · [返回学习目录](../README.md) · [下一课](../phase-1/03-multi-turn.md) · 功能提交 `8047bf4`
