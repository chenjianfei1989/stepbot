# 第 14 节 同一轮中的连续工具调用

读懂模型请求、工具结果和下一次模型请求如何组成一个有上限的循环。

## 跟做路线

1. **开跑前**　先会看第 13 节的工具活动。离线示例验证消息关联，真实练习需要工具型模型。
2. **读源码时**　在 `generate_reply()` 画出两次模型往返，给其中一条 `tool_call_id` 标出生成和回传的位置。
3. **学完后**　能用活动记录核对 56、60、20 三个中间结果，并解释结果如何进入下一次请求。

## 本节讲解内容

- 每次模型响应可以包含多项调用。当前版本按调用索引收集流式片段，再按顺序执行同批请求。
- 每个结果都带回原来的调用 ID。普通调用与脚本子步骤共用每轮五次的额度。达到上限后请求模型给出最终回复。
- 工具请求与结果在本轮内继续传给模型。完成时持久化一对用户与助手消息，中间工具记录仍属于本轮运行过程。

## 功能是怎么跑起来的

模型可以返回文字，也可以提出工具请求。收到调用后，StepBot 在同一轮消息里记录助手调用，再追加对应的工具结果，然后重新请求模型。最终文字完成后才保存一轮问答。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | `generate_reply()` 的请求循环，以及 `_append_tool_result()` 如何回传结果 | [tool_turn.py](../../../stepbot/conversation/tool_turn.py) |
| 2 | _stream_content()，看如何按索引组装同批调用 | [model.py](../../../stepbot/model.py) |
| 3 | ToolRegistry.run()，看参数如何交给工具 | [registry.py](../../../stepbot/tools/registry.py) |

## 核心代码逐段讲解

### 1. 决定本次请求还能否调用工具

当前源码 [tool_turn.py](../../../stepbot/conversation/tool_turn.py)

```python
while True:
    has_tool_calls_remaining = tool_count < MAX_TOOL_CALLS
    text, calls = read_model_reply(
        model, messages, tools=definitions, allow_tools=has_tool_calls_remaining,
        on_chunk=on_chunk, check_cancelled=check_cancelled,
    )
    replies.append(text)
```

`tool_count` 统计这一轮已占用的调用额度，包含脚本预留的子步骤。`has_tool_calls_remaining` 是本轮还有没有调用额度的布尔值。`definitions` 保存已启用工具及其参数说明。到达 5 次后，程序继续发一次请求，告知模型生成最终文字。模型主动给出文字时也可提前结束。

### 2. 用调用 ID 对应工具结果

当前源码 [tool_turn.py](../../../stepbot/conversation/tool_turn.py)

```python
messages.append({
    "role": "tool",
    "tool_call_id": call["id"],
    "content": json.dumps(payload, ensure_ascii=False),
})
```

`_append_tool_result()` 将工具输出及其来源信息写入 `role: tool` 消息。同批有多个调用时，每个结果都带自己的 ID。超额的调用也收到一条未执行的结果，模型可以知道该项没有成功。

## Python 语法专题

### `while True` 和显式结束条件

这与 Java 的无限循环类似。读这种代码时，可以先圈出所有 `return` 和 `raise`，再看哪些分支增加计数，确认循环会有限结束。

### 列表与结构化字典的组合

`messages` 是有序列表，元素按角色使用不同字段。Java 中可用不同记录类建模。这里用 Python 字典是为了同一个列表能直接变成请求 JSON。

## 最小可运行示例

将下方独立示例保存为 `demo_14.py`。在项目根目录用 `uv run python demo_14.py` 运行。

```python
results = {"call-1": 6, "call-2": 18}
messages = [
    {"role": "tool", "tool_call_id": call_id, "content": str(value)}
    for call_id, value in results.items()
]
assert [message["tool_call_id"] for message in messages] == ["call-1", "call-2"]
```

列表推导式按迭代顺序生成结果消息，ID 保留了调用与结果的对应关系。

### 再跑一次项目自己的工具循环

将下方代码保存为 `demo_tool_turn.py`，在项目根目录运行 `uv run python -B demo_tool_turn.py`。模型用两次固定回应起步，计算和结果回传使用项目源码。

```python
import json
from unittest.mock import Mock, patch

from stepbot.conversation.tool_turn import generate_reply
from stepbot.tools import CALCULATOR, ToolRegistry

model = Mock()
call = {
    "id": "call-1",
    "type": "function",
    "function": {
        "name": "calculator",
        "arguments": '{"operation":"multiply","left":"7","right":"8"}',
    },
}
with patch(
    "stepbot.conversation.tool_turn.read_model_reply",
    side_effect=[("", [call]), ("算完了", [])],
) as read_reply, patch("stepbot.logs.runtime_log._write"):
    messages = [{"role": "user", "content": "请算 7×8"}]
    reply = generate_reply(model, ToolRegistry(CALCULATOR), messages, session_id="demo")

tool_request, tool_result = messages[-2:]
print("模型请求次数", read_reply.call_count)
print("调用 ID", tool_request["tool_calls"][0]["id"], tool_result["tool_call_id"])
print("计算结果", json.loads(tool_result["content"])["result"])
print("最终回复", reply)
```

```text
模型请求次数 2
调用 ID call-1 call-1
计算结果 56
最终回复 算完了
```

第一轮模拟模型返回调用，`generate_reply()` 才会执行计算器。在 [tool_turn.py](../../../stepbot/conversation/tool_turn.py) 的 `messages.append()` 两处下断点，观察请求工具的 `assistant` 消息和记载结果的 `tool` 消息依次加入。循环再次调用 `read_model_reply()` 时，两条消息已经在列表里。收到第二次回应且没有新调用，循环就返回最终文本。

## StepBot 动手练习与参考答案

启用计算器，要求「分三次调用计算器，先算 7×8，给结果加 4，再除以 3」。对照终端活动确认是否实际执行三次，预期结果是 20。

**参考答案**

- 三次计算的中间值应是 `56`、`60`、`20`。若模型直接推算，可能拿到正确结果但调用次数更少，练习时以工具活动为准。
- 工具消息只服务本轮请求链。数据库保存的是当轮用户问题与最终回复，恢复旧会话时不会复原中间工具消息。

[上一课](../phase-2/13-tool-activity.md) · [返回学习目录](../README.md) · [下一课](../phase-2/15-datetime-wait.md) · 功能提交 `6185158`
