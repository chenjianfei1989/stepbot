# 第 03 节 支持同一会话中的多轮对话

你对 StepBot 说「我的测试名字是青藤七号」，接着问「我刚才说的名字是什么？」。要回答第二条问题，模型需要同时收到前一轮问答和这次追问。本节从这两次输入出发，看 StepBot 怎样组织消息、发起请求并保存新的一轮。

## 跟做路线

1. **开跑前**　先看第 02 节的 `messages`。可以用本节替身观察两轮请求，或准备模型和 MySQL 后调试真实会话。
2. **读源码时**　在 `Conversation.answer()` 观察组装好的 `messages`，再在 `_save_turn()` 对照保存前后的 `self.history`。
3. **学完后**　能解释第二轮的三个聊天角色从哪里来，以及第二轮保存失败为何不会进入下一次请求。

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

把下面代码保存在项目根目录的 `demo_multi_turn.py`，运行 `uv run python -B demo_multi_turn.py`。这里使用真实的 `Conversation`，模型每次返回固定文字，数据库用 `Mock` 记录写入。用第 02 节刚认识的 `messages` 验证多轮，无需账号和数据库。

```python
from unittest.mock import Mock, patch

from stepbot.conversation.chat import Conversation
from stepbot.tools import ToolRegistry

def fixed_reply(*args, **kwargs):
    # 每次请求都得到一个可关闭的新生成器。
    yield "收到"


model = Mock()
model.stream_reply.side_effect = fixed_reply
sessions = Mock()
sessions.create.return_value = "0" * 32
chat = Conversation(model, sessions, None, ToolRegistry())

with patch("stepbot.logs.runtime_log._write"):
    chat.answer("我的测试名字是青藤七号")
    chat.answer("我刚才说的测试名字是什么？")

for call in model.stream_reply.call_args_list:
    messages = call.args[0]
    print([message["role"] for message in messages])
    print([message["content"] for message in messages])

print("保存轮次", [call.args[1] for call in sessions.append_turn.call_args_list])
print("保存后的内存消息数", len(chat.history))
```

```text
['user']
['我的测试名字是青藤七号']
['user', 'assistant', 'user']
['我的测试名字是青藤七号', '收到', '我刚才说的测试名字是什么？']
保存轮次 [1, 2]
保存后的内存消息数 4
```

第二次的请求列表有三条消息，最后一条来自当前输入。第二轮保存后，内存历史有四条消息，因为这一轮的回复也已加入。

## StepBot 动手练习与参考答案

1. 在 [chat.py](../../../stepbot/conversation/chat.py) 的 `Conversation.answer()` 里找 `messages` 的赋值。用 IDE 调试上面的文件，在赋值完成后查看第二次调用的 `messages`。
2. 再到 `_save_turn()`，比较 `append_turn()` 前后，以及 `self.history.extend(...)` 前后的消息数量。假设 `append_turn()` 抛出异常，沿执行顺序推断下一次请求会带哪几条历史。
3. 配好模型和 MySQL 后，可在普通终端做同样的两轮练习，确认能追问测试名字。真实环境如启用了系统提示，列表开头还可能有一条 `system` 消息，三条聊天消息的相对顺序保持一致。

**参考答案**　第一次只发送用户消息。第二次先带上第一轮保存的用户消息和助手回复，再追加当前问题。如果第二轮写库失败，代码在 `extend()` 前退出，内存仍只保留第一轮。

[上一课](../phase-1/02-model-request.md) · [返回学习目录](../README.md) · [下一课](../phase-1/04-new-session.md) · 功能提交 `b20730d`
