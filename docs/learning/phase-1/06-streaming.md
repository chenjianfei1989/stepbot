# 第 06 节 逐段接收并显示模型回复

顺着数据流找到每段文字在哪里产生、显示，以及整条回复何时保存。

## 跟做路线

1. **开跑前**　先看第 02 节如何接收响应。先读本节流片段示例，真实演示需要模型支持流式输出。
2. **读源码时**　跟踪一个文本片段从 `_stream_content()` 到终端回调，再比较保存完整回复的时机。
3. **学完后**　能区分屏幕出现的多个片段和持久化的一条助手消息。

## 本节讲解内容

- 含 `yield` 的函数在调用时返回生成器。迭代时才执行到下一个 `yield`，可以逐段消费模型输出。
- `_event_data()` 根据空行分隔 SSE 事件。模型客户端再从事件里提取文本，`yield from` 把子迭代器的输出继续交给上层。
- `print(..., end="", flush=True)` 让片段在同一行及时显示。`"".join(parts)` 合成最终文本，再存一轮完整问答。

## 功能是怎么跑起来的

模型客户端从 HTTP 连接一行行读数据，先拼出一个 SSE 事件，再提取其中的 `delta.content`。会话层把片段交给终端显示，同时积攒完整文本。模型确认这一轮结束后，程序才保存最终回复。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | _event_data()、_stream_content()、ModelClient.stream_reply()，顺着网络数据走 | [model.py](../../../stepbot/model.py) |
| 2 | `read_model_reply()` 收集片段，`Conversation.answer()` 保存一轮问答 | [model.py](../../../stepbot/model.py)、[chat.py](../../../stepbot/conversation/chat.py) |
| 3 | _show_reply()，看终端如何逐段打印 | [terminal.py](../../../stepbot/cli/terminal.py) |

## 核心代码逐段讲解

### 1. 按空行组装一条 SSE 事件

当前源码 [model.py](../../../stepbot/model.py)

```python
if not line:
    if fields:
        yield "\n".join(fields)
        fields.clear()
elif line.startswith("data:"):
    fields.append(line[5:].removeprefix(" "))
```

一条事件可能包含多行 `data:`。遇到空行，代码将这一条事件的各个字段合并后交给下一层，然后清空临时列表。

### 2. 转交流式生成器

当前源码 [model.py](../../../stepbot/model.py)

```python
with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
    if response.headers.get_content_type() != "application/json":
        yield from _stream_content(response, check_cancelled)
        return
```

`yield from` 会把子生成器产出的值逐个向上传递。模型服务器继续保持连接时，终端也有机会显示已经收到的片段。

## Python 语法专题

### 生成器的分段执行

执行含 `yield` 的函数调用会创建生成器。`for` 每取一次值，函数就继续运行到下一个 `yield`。可以先用 Java 的 `Iterator` 理解逐项读取，再观察 Python 怎样自动保存函数的局部状态。

### `yield from` 与字符串拼接

`yield from source` 适合把已有迭代器逐项转交给上层。收到各段后，会话层用 `"".join(parts)` 组成完整回复，避免在网络循环里反复复制已经累积的字符串。

## 最小可运行示例

将下方独立示例保存为 `demo_06.py`。在项目根目录用 `uv run python demo_06.py` 运行。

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

## StepBot 动手练习与参考答案

在普通终端请求一段几句话的回复。随后用会话 ID 恢复或在测试库查看该轮，确认数据库保存的是一条完整助手消息。

**参考答案**

- 终端每次看到的是某个 `delta.content` 对应的文字片段。数据库里保存的是结束后拼好的最终回复。
- 连接在完整回复前断开会报错。虽然此前的片段可能已经显示，未完成的一轮不会进入历史。

[上一课](../phase-1/05-mysql-session.md) · [返回学习目录](../README.md) · [下一课](../phase-1/07-single-shot.md) · 功能提交 `3a5cd96`
