# 第 11 节 中止正在生成的回复

厘清中止信号、模型网络读取和最终保存之间的关系。

## 跟做路线

1. **开跑前**　先了解第 06 节的回复片段。在普通终端或 TUI 建一个测试会话。
2. **读源码时**　对一条长回复触发取消，跟踪取消信号如何到达读取循环和保存边界。
3. **学完后**　取消后还能输入下一问，恢复会话时只看到已完成并保存的问答。

## 本节讲解内容

- 普通终端用队列接收后台线程的输出，主线程可以响应 Ctrl+C。TUI 通过 Esc 或「停止」设置同一个类型的中止信号。
- `threading.Event` 可对照一个线程间共享的信号。线程在收到数据或等待完成时检查它；远端数据还没到时，终端也可以先恢复输入。
- `TurnControl.begin_save()` 让取消与保存的边界可预测。中止的半轮不写入 MySQL；开始落库后，已完整生成的回复会保存。

## 功能是怎么跑起来的

普通命令行发起一轮后，让后台线程等待网络，主线程定时从队列取事件。Ctrl+C 由主线程捕获并设置取消信号。工作线程收到下一段数据或等待被唤醒后，会检查这个信号并结束该轮。TUI 用 Esc 或停止按钮触发相同机制。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | _show_reply()，看队列等待和 Ctrl+C | [terminal.py](../../../stepbot/cli/terminal.py) |
| 2 | TurnControl.cancel()、check()、begin_save()，看取消边界 | [turn.py](../../../stepbot/conversation/turn.py) |
| 3 | ModelClient 流式解析中的 check_cancelled | [model.py](../../../stepbot/model.py) |
| 4 | ChatApp.action_stop()，看界面何时恢复输入 | [tui.py](../../../stepbot/cli/tui.py) |

## 核心代码逐段讲解

### 1. 主线程分次等待队列更新

当前源码 [terminal.py](../../../stepbot/cli/terminal.py)

```python
update = updates.get(timeout=0.1)
if update is None:
    return
if isinstance(update, Exception):
    raise update
```

0.1 秒是队列等待周期。网络在后台读取，主线程仍有机会响应终端输入。`None` 表示工作线程完成，异常对象会在主线程重新抛出。

### 2. 序列化取消和保存

当前源码 [turn.py](../../../stepbot/conversation/turn.py)

```python
def begin_save(self) -> None:
    """确认本轮仍可保存，并结束可取消阶段。"""
    # 与 cancel() 共用一把锁，避免已同意中止的回复同时开始保存。
    with self._lock:
        self.check()
        self._saving = True
```

`cancel()` 和 `begin_save()` 使用同一把锁。若取消先成功，`check()` 会抛出异常。若保存先开始，取消调用会返回 `False`。

## Python 语法专题

### `Event` 和 `Lock` 分工

`Event` 负责传递信号，`Lock` 保证涉及多个步骤的判断只由一个线程同时执行。可与 Java 的线程信号、`synchronized` 或 `ReentrantLock` 类比。

### 队列中的联合类型

`Queue[str | ToolActivity | ToolApproval | Exception | None]` 表达队列允许放入的类型。主线程用 `isinstance()` 和 `is None` 分流，匹配到文本时才打印回复片段。

## 最小可运行示例

将下方独立示例保存为 `demo_11.py`。在项目根目录用 `uv run python demo_11.py` 运行。

```python
from stepbot.conversation.turn import TurnCancelled, TurnControl

control = TurnControl()
assert control.cancel()
try:
    control.check()
except TurnCancelled:
    print("这一轮已中止")
```

`check()` 观察到已设置的中止信号，抛出 `TurnCancelled`。

## StepBot 动手练习与参考答案

让模型生成较长的文本，看到片段后按 Ctrl+C，或在 TUI 按 Esc。再问一条新问题，然后恢复该会话，确认只看见完成的问答。

**参考答案**

- Ctrl+C 或 Esc 后可以继续输入。被取消的问答不会出现在恢复后的会话历史里。
- 终端可以先恢复输入。已挂起的网络读还可能等到下一段数据或超时，所以程序也会忽略旧轮次迟到的界面更新。

[上一课](../phase-1/10-terminal-ui.md) · [返回学习目录](../README.md) · [下一课](../phase-2/12-calculator.md) · 功能提交 `cf4557e`
