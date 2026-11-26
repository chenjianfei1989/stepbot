# 第 03 节 支持同一会话中的多轮对话

理解模型如何通过一组带角色的消息回答需要上下文的追问。

## 读懂源码

- `ChatMessage(TypedDict)` 给字典键和取值提供类型提示。运行时消息仍是普通 `dict`，IDE 可以提示 `role`、`content`。
- `[*history, user_message]` 把已有元素展开到新列表，再追加当前消息。这个复制只到列表这一层，里面的字典仍然共享。
- StepBot 把用户消息和助手回复成对保存。只有本轮完整结束且写入成功，才把两条消息加进内存历史。

[model.py](../../../stepbot/model.py) · [chat.py](../../../stepbot/chat.py)

## 最小练习

```python
history = [{"role": "user", "content": "我的名字是青藤"}]
current = {"role": "user", "content": "我叫什么"}
request = [*history, current]

assert len(request) == 2 and len(history) == 1
assert request[0] is history[0]
```

请求有两条消息，历史仍只有一条，且第一条字典对象被共享。

## 在 StepBot 中验证

在同一个 StepBot 会话里先告诉模型一个自编名字，再追问。随后到 `Conversation.answer()` 找出当前版本从哪里切出上下文，以及何时追加用户和助手消息。

[返回学习目录](../README.md) · 功能提交 `b20730d`
