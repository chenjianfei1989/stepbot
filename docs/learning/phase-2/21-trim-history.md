# 第 21 节 查看历史并裁剪模型上下文

分清持久化的完整历史与本次请求发送的上下文。

## 读懂源码

- `/history` 报告两组轮数。每轮对应历史列表中一条用户消息和一条助手消息，因此消息数除以 2 得到轮数。
- `/trim N` 更新切片起点，发送时使用 `self.history[self._context_start :]`。同一次运行里继续调大 N 不会把已经裁掉的消息重新加回。
- MySQL 轮次编号始终依据完整历史。用 `--resume` 重启会从 MySQL 加载全部历史，并从完整上下文开始。

[chat.py](../../../stepbot/chat.py) · [main.py](../../../main.py) · [tui.py](../../../stepbot/tui.py) · [session.py](../../../stepbot/session.py)

## 最小练习

```python
history = ["用户一", "助手一", "用户二", "助手二"]
keep_turns = 1
start = max(0, len(history) - keep_turns * 2)
assert history[start:] == ["用户二", "助手二"]
assert len(history) == 4
```

请求只拿到第二轮，保存历史仍包含四条消息。

## 在 StepBot 中验证

在测试会话聊两轮后运行 `/history`，再执行 `/trim 0` 和 `/history`。退出并用 `--resume` 进入，比较裁剪前、裁剪后和恢复后的轮数。

[返回学习目录](../README.md) · 功能提交 `d58f406`
