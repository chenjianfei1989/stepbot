# 第 06 节 逐段接收并显示模型回复

顺着数据流找到每段文字在哪里产生、显示，以及整条回复何时保存。

## 读懂源码

- 含 `yield` 的函数在调用时返回生成器。迭代时才执行到下一个 `yield`，可以逐段消费模型输出。
- `_event_data()` 根据空行分隔 SSE 事件。模型客户端再从事件里提取文本，`yield from` 把子迭代器的输出继续交给上层。
- `print(..., end="", flush=True)` 让片段在同一行及时显示。`"".join(parts)` 合成最终文本，再存一轮完整问答。

[model.py](../../../stepbot/model.py) · [chat.py](../../../stepbot/chat.py) · [main.py](../../../main.py)

## 最小练习

```python
def fragments():
    yield "你好"
    yield "，Andy"

reply = []
for fragment in fragments():
    print(fragment, end="", flush=True)
    reply.append(fragment)
print()
assert "".join(reply) == "你好，Andy"
```

片段依次显示，最后得到和终端一致的完整字符串。

## 在 StepBot 中验证

在普通终端请求一段几句话的回复。随后用会话 ID 恢复或在测试库查看该轮，确认数据库保存的是一条完整助手消息。

[返回学习目录](../README.md) · 功能提交 `3a5cd96`
