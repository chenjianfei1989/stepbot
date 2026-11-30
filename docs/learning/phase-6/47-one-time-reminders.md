# 第 47 节 创建一次性定时提醒

输入 `/schedule add 5 检查测试报告` 后，终端立即给出提醒编号。后台线程到点记录完成，你可以在等提醒的同时继续输入。

## 跟做路线

1. **开跑前**　先用本节的内存调度器，不需要模型或数据库。设一次短提醒和一次用于取消的提醒。
2. **读源码时**　观察提醒编号、截止值及触发时的状态，再跟到终端展示。
3. **学完后**　能区别已完成和已取消，且取消的提醒到期不会触发。

## 本节讲解内容

- 跟踪 `add`、`list`、`show` 和 `cancel`，区分提醒的创建、完成和取消。
- 理解为何显示时间用 `datetime`，而判断时间到了没有用 `monotonic()`。
- 用 Java 的锁和条件变量理解 Python 的 `Condition`、`wait()` 和 `notify()`。

## 功能是怎么跑起来的

`/schedule add` 由终端命令处理器解析。`Scheduler.add()` 生成编号和截止时间，在共享字典中保存一条 `pending` 记录，再唤醒工作线程。线程选出最早到期的提醒，等到截止时间，把记录更新为 `completed`。

到点后可用 `/schedule show` 主动查看完成时间和原提醒文字。一次性提醒的编号显示为 `#1`，查询时用数字 `1`。同一个进程里使用 `/new` 还能查到，整个进程退出后，记录随内存释放。

## 核心代码位置

| 阅读顺序 | 位置 | 关注点 |
| --- | --- | --- |
| 1 | [commands.py](../../../stepbot/scheduling/commands.py) 的 `parse_schedule_command()` 和 `manage_schedule()` | 拆分命令，保留提醒正文里的空格 |
| 2 | [scheduler.py](../../../stepbot/scheduling/scheduler.py) 的 `ScheduledReminder` 和 `Scheduler.add()` | 记录展示时间和单调时钟截止值 |
| 3 | 同文件的 `Scheduler.running()` 和 `_work()` | 启停线程，到期时更新状态 |
| 4 | [test_scheduler.py](../../../tests/test_scheduler.py) | 不调用模型，验证终端创建、完成和取消 |

## 核心代码逐段讲解

工作线程持有 `Condition` 的锁，先从等待中的记录里找最近的一条，再计算剩余秒数。下面摘出等待部分。

```python
pending = (reminder for reminder in self._reminders.values() if reminder.state == "pending")
next_reminder = min(pending, key=lambda reminder: reminder.deadline, default=None)
if next_reminder is None:
    self._changed.wait()
    continue
remaining = next_reminder.deadline - monotonic()
if remaining > 0:
    self._changed.wait(remaining)
    continue
```

`wait()` 等待期间会释放锁，另一个线程才能创建或取消提醒。收到通知或达到等待时间后，线程重新拿到锁，回到循环顶部检查最新状态。例如原计划在 30 秒后执行，此时新建一个 1 秒的提醒，`notify()` 会让线程重新选择目标。

## Python 语法专题

- `(reminder for ... if ...)` 是生成器表达式，按需产出等待中的记录，类似 Java Stream 的 `filter`。`min(..., key=...)` 只用 `key` 的返回值比较，最后返回原记录。
- `lambda reminder: reminder.deadline` 是单表达式函数，类似 `reminder -> reminder.deadline()`。`default=None` 表示没有元素时返回 `None`。
- `@dataclass(frozen=True)` 生成初始化等常用方法，并阻止普通字段赋值。`replace(reminder, state="completed")` 创建更新后的对象，像从一个 Java record 构造新的 record。
- `monotonic()` 适合算经过多久，可类比 `System.nanoTime()`。它的数值没有可展示的日历含义，给人看的计划时间另存为带时区的 `datetime`。

## 最小可运行示例

将下面代码保存为项目根目录的 `demo_47.py`，执行 `uv run python demo_47.py`。它直接复用调度器，不连接模型或数据库。

```python
from time import monotonic, sleep
from stepbot.scheduling.scheduler import Scheduler

scheduler = Scheduler()
with scheduler.running():
    reminder = scheduler.add(1, "检查测试报告")
    assert scheduler.get(reminder.id).state == "pending"
    timeout_at = monotonic() + 5
    while scheduler.get(reminder.id).state == "pending" and monotonic() < timeout_at:
        sleep(0.02)
    completed = scheduler.get(reminder.id)
    assert completed.state == "completed"
    print(completed.state, completed.message)
```

预期输出 `completed 检查测试报告`。离开 `with` 时，调度器会通知线程停止并等待它结束。

## StepBot 动手练习与参考答案

1. 在普通 StepBot 对话中输入 `/schedule add 5 检查测试报告`，记下实际编号。立即输入 `/schedule list`，再等约 5 秒用 `/schedule show 1` 查询，替换命令里的数字。
2. 创建一条 30 秒提醒，立即执行 `/schedule cancel 实际编号`，再查询，预期显示「已取消」。取消和完成都会结束等待状态，但只有完成的记录有完成时间。
3. 比较 `/new` 和 `/exit` 后重新启动。`/new` 更换会话，仍然沿用同一个调度器。重启会创建新调度器，旧的一次性提醒查不到。

[上一课](../phase-5/46-extension-background-services.md) · [返回学习目录](../README.md) · [下一课](../phase-6/48-recurring-reminders.md) · 功能提交 `19504a9`
