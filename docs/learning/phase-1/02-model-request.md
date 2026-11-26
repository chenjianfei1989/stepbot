# 第 02 节 接入一个模型服务

读懂一条终端问题如何变成 HTTP 请求，并识别配置错误与模型服务错误。

## 读懂源码

- `ModelClient.from_env()` 是带 `@classmethod` 的具名构造入口，接收类自身 `cls`，可以对照 Java 的静态工厂方法。
- 配置依次取进程环境变量、项目 `.env`、默认值。基础地址、模型 ID 和密钥各有用途。客户端会在基础地址后拼接 `/chat/completions`。
- 模型消息是可以序列化为 JSON 的字典和列表。`ModelError` 把 HTTP、超时和配置失败变成终端可读的提示。

[config.py](../../../stepbot/config.py) · [model.py](../../../stepbot/model.py) · [main.py](../../../main.py)

## 最小练习

```python
import json

messages = [{"role": "user", "content": "你好"}]
body = {"model": "demo-model", "messages": messages}
data = json.dumps(body, ensure_ascii=False).encode("utf-8")
assert json.loads(data)["messages"][0]["content"] == "你好"
```

请求数据是 UTF-8 字节，解码后能取回原始中文内容。

## 在 StepBot 中验证

完成 `.env` 的模型与 MySQL 配置后，运行 `uv run python main.py --once "请只回复 TEST-OK"`。对照源码找出构造请求体、发送请求、解析回复的三个位置。

[返回学习目录](../README.md) · 功能提交 `8047bf4`
