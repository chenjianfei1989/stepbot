# 第 04 节 开启新会话

把终端命令和普通消息分开处理，理解新会话与旧会话的状态边界。

## 读懂源码

- 普通终端先匹配 `/new`，完成后用 `continue` 进入下一次输入。该命令由 StepBot 在本地处理。
- `Conversation.start_new()` 先拿到新会话 ID，再清空内存历史和裁剪标记。创建失败时，旧会话仍能继续使用。
- `list.clear()` 会修改原列表。它通常比直接赋值 `history = []` 更容易让持有同一个列表引用的代码观察到变化。

[main.py](../../../main.py) · [chat.py](../../../stepbot/chat.py) · [tui.py](../../../stepbot/tui.py)

## 最小练习

```python
history = ["第一轮"]
view = history
history.clear()

assert view == []
assert view is history
```

现有引用看到的是同一个被清空的列表。

## 在 StepBot 中验证

告诉 StepBot 一个名字，记下会话 ID，然后输入 `/new` 再追问。观察新 ID 和上下文变化。原 ID 仍应能通过 `--resume` 恢复。

[返回学习目录](../README.md) · 功能提交 `57a6ea8`
