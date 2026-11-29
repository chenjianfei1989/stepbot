# 第 03 节 支持同一会话中的多轮对话

你对 StepBot 说「我的测试名字是青藤七号」，接着问「我刚才说的名字是什么？」。要回答第二条问题，模型需要同时收到前一轮问答和这次追问。本节从这两次输入出发，看 StepBot 怎样组织消息、发起请求并保存新的一轮。

## 本节讲解内容

- 用 `TypedDict` 和 `Literal` 表达一条消息的结构。
- 读懂列表切片、`*列表` 展开和 `list.extend()`，分清它们什么时候会修改原对象。
- 分清完整历史、本次发给模型的消息，以及 MySQL 中的对话轮次。
- 说明回复中途失败或保存失败时，下一轮会带上哪些内容。

## 功能是怎么跑起来的

假设这是一个刚创建的会话。第一轮输入后，模型给出回复，StepBot 保存这对问答。第二轮发送时，请求里按顺序有三条消息。

| 顺序 | 角色 | 内容示例 |
| --- | --- | --- |
| 1 | `user` | 我的测试名字是青藤七号。 |
| 2 | `assistant` | 收到，我记住了。 |
| 3 | `user` | 我刚才说的测试名字是什么？ |

前两条来自会话历史，第三条是当前输入。助手的上一条回复也会带上，这样模型还能理解「你刚才说的第二点」之类的追问。请求结束前，当前输入暂时只出现在请求消息里。

## 核心代码位置

| 阅读顺序 | 类或方法 | 看什么 |
| --- | --- | --- |
| 1 | `run_interactive()` 和 `_show_reply()` | 用户输入如何交给会话对象。 [terminal.py](../../../stepbot/cli/terminal.py) |
| 2 | `Conversation.answer()` | 如何构造当前请求、接收回复和保存一轮。 [chat.py](../../../stepbot/conversation/chat.py) |
| 3 | `ChatMessage` 和 `ModelClient.stream_reply()` | 消息字典有哪些字段，客户端如何发送这些消息。 [model.py](../../../stepbot/model.py) |
| 4 | `SessionStore.append_turn()` | 怎样把一对问答插入 MySQL 的同一行。 [session.py](../../../stepbot/session.py) |

## 核心代码逐段讲解

### 1. 为当前问题创建消息

下面是把当前问题拼到历史之后的代码。

```python
prompt = document_prompt(question, matches) if matches else question
messages: list[ModelMessage] = [
    *self.history[self._context_start :], {"role": "user", "content": prompt},
]
```

普通对话里 `prompt` 就是用户输入，文档问答会在其中加入检索到的片段。列表用 `self.history[self._context_start :]` 取出一段历史，再用 `*` 把这些元素逐个放进新列表，最后放入本轮的用户消息。

初次启动或刚执行完 `/new` 时，`_context_start` 是 0。当前版本也支持 `/trim`，它会让这次运行从较靠后的历史位置开始取消息。即使做过裁剪，`self.history` 仍保留已经加载和保存的全部问答。

### 2. 把消息交给模型

```python
text, calls = read_model_reply(
    model, messages, tools=definitions, allow_tools=has_tool_calls_remaining,
    on_chunk=on_chunk, check_cancelled=check_cancelled,
)
```

`generate_reply()` 调用 `read_model_reply()`，后者返回一个二元组。左边的 `text, calls` 按位置接收两个值，这种写法叫**解包**。这里 `text` 是这次模型响应的文本，`calls` 是模型提出的工具调用列表。普通问答可以直接收到文字，模型请求工具时则会先处理中间调用，再去请求最终回复。完整回复收齐后，才会进入保存步骤。[tool_turn.py](../../../stepbot/conversation/tool_turn.py)

### 3. 先保存数据库，再更新内存

```python
self._sessions.append_turn(self.session_id, len(self.history) // 2 + 1, user_message["content"], reply)
self.history.extend((user_message, {"role": "assistant", "content": reply}))
```

`len(self.history)` 是消息条数。每轮固定有两条消息，用 `// 2` 得到已保存轮数，再加 1 得到新轮次。比如当前有四条历史消息，新轮次就是 3。这里用完整历史计算编号，所以裁剪上下文以后仍能接着原编号存储。

`extend()` 把括号里的两条消息逐条加进原列表。若写成 `self.history.append((user_message, assistant_message))`，列表只会增加一个元组。模型需要的是平铺排列的消息字典。

流式回复传到一半就断开时，程序不会走到 `append_turn()`。数据库写入失败时，异常会先离开这段代码，`extend()` 也不会执行。因此，即使终端已经显示过片段，下一次请求仍从此前成功保存的历史继续。

## Python 语法专题

### `TypedDict` 和 `Literal`

```python
class ChatMessage(TypedDict):
    role: Literal["user", "assistant"]
    content: str
```

`TypedDict` 描述一个字典应该有哪些键，以及每个键应该放什么类型的值。这里 `role` 的候选值是 `"user"` 和 `"assistant"`，`content` 应为字符串。把 `role` 误写成 `"bot"` 时，配置了类型检查的 IDE 可以提示问题，但 Python 运行时仍能构造这个字典。

Java 里的 `Map<String, String>` 能表达键和值都是字符串。`TypedDict` 还可以表达必填键和每个键各自的取值范围，同时保留字典的 JSON 序列化方式。

### 切片、展开和浅复制

`history[start:]` 从索引 `start` 取到末尾。方括号里的 `*history` 则相当于「在这个位置放入历史的每个元素」。只看展开和追加，可以用 Java 的 `new ArrayList<>(history)` 再执行 `add(userMessage)` 来对照。

两边是不同的列表，但已经存在的消息字典由两边共享。向新列表追加一项，原列表长度不变。修改共享字典内部的字段，原列表读到的值也会变。StepBot 在构造请求时只读已有消息，更新的是新列表和当轮新增的消息。

## 最小可运行示例

把下面代码保存成 `demo_multi_turn.py`，运行 `uv run python demo_multi_turn.py`。这个例子只用 Python 标准库。

```python
from typing import Literal, TypedDict


class ChatMessage(TypedDict):
    role: Literal["user", "assistant"]
    content: str


history: list[ChatMessage] = [
    {"role": "user", "content": "我的测试名字是青藤七号"},
    {"role": "assistant", "content": "收到"},
]
question: ChatMessage = {"role": "user", "content": "我的测试名字是什么？"}
request = [*history, question]

print(len(history), len(request))
print(request is history, request[0] is history[0])

request[0]["content"] = "修改了已有消息"
print(history[0]["content"])

reply: ChatMessage = {"role": "assistant", "content": "青藤七号"}
history.extend((question, reply))
print(len(history), len(history) // 2)
```

运行后会看到这四行输出。

```text
2 3
False True
修改了已有消息
4 2
```

`is` 判断是否为同一个对象，可以类比 Java 对两个引用使用 `==`。看到 `False True`，就能判断外层列表是新的，第一条消息字典是共享的。示例特意修改这个字典来观察现象。

## StepBot 动手练习与参考答案

1. 启动一个新会话。运行 `uv run python main.py`，输入「我这次的测试名字是青藤七号，请只回复收到」。
2. 在同一会话里再输入「我刚才说的测试名字是什么？」。如果用 IDEA 调试，可以在 `messages = ...` 后的第一条语句设置断点，检查局部变量 `messages` 中的三条消息。
3. 思考如果第二轮数据库保存失败，下一次请求里会包含第二轮的输入和回复吗？回看 `append_turn()` 和 `extend()` 的执行顺序。

**参考答案**

- 第二轮请求应按 `user → assistant → user` 排列。即使第一条助手回复只写了「收到」，测试名字仍在第一条用户消息里。
- 没有进行裁剪时，第二轮保存成功之后，内存历史从两条消息增到四条。如果保存失败，内存仍只有第一轮，下次请求从第一轮继续。

[返回学习目录](../README.md) · 功能提交 `b20730d`
