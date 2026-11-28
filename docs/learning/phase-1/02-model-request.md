# 第 02 节 接入一个模型服务

读懂一条终端问题如何变成 HTTP 请求，并识别配置错误与模型服务错误。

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
| 2 | ModelClient.from_env() 和 stream_reply()，看客户端怎样准备并发送请求 | [model.py](../../../stepbot/model.py) |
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

将下方独立示例保存为 `demo_02.py`。在项目根目录用 `uv run python demo_02.py` 运行。

```python
import json

messages = [{"role": "user", "content": "你好"}]
body = {"model": "demo-model", "messages": messages}
data = json.dumps(body, ensure_ascii=False).encode("utf-8")
assert json.loads(data)["messages"][0]["content"] == "你好"
```

请求数据是 UTF-8 字节，解码后能取回原始中文内容。

## StepBot 动手练习与参考答案

完成 `.env` 的模型与 MySQL 配置后，运行 `uv run python main.py --once "请只回复 TEST-OK"`。对照源码找出构造请求体、发送请求、解析回复的三个位置。

**参考答案**

- 模型地址、模型 ID 和密钥分别决定请求去哪、调用哪个模型、用什么身份访问。
- 只有发出请求后才会遇到服务的 HTTP 错误。缺失配置可以在 `ModelClient.from_env()` 里提前发现。请求体是在 `stream_reply()` 中组装的。

[返回学习目录](../README.md) · 功能提交 `8047bf4`
