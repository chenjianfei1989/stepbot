# 第 11 节 中止正在生成的回复

厘清中止信号、模型网络读取和最终保存之间的关系。

## 读懂源码

- 普通终端用队列接收后台线程的输出，主线程可以响应 Ctrl+C。TUI 通过 Esc 或「停止」设置同一个类型的中止信号。
- `threading.Event` 可对照一个线程间共享的信号。线程在收到数据或等待完成时检查它；远端数据还没到时，终端也可以先恢复输入。
- `TurnControl.begin_save()` 让取消与保存的边界可预测。中止的半轮不写入 MySQL；开始落库后，已完整生成的回复会保存。

[main.py](../../../main.py) · [chat.py](../../../stepbot/chat.py) · [model.py](../../../stepbot/model.py) · [tui.py](../../../stepbot/tui.py)

## 最小练习

```python
from stepbot.chat import TurnCancelled, TurnControl

control = TurnControl()
assert control.cancel()
try:
    control.check()
except TurnCancelled:
    print("这一轮已中止")
```

`check()` 观察到已设置的中止信号，抛出 `TurnCancelled`。

## 在 StepBot 中验证

让模型生成较长的文本，看到片段后按 Ctrl+C，或在 TUI 按 Esc。再问一条新问题，然后恢复该会话，确认只看见完成的问答。

[返回学习目录](../README.md) · 功能提交 `cf4557e`
