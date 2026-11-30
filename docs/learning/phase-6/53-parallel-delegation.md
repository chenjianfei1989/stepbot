# 第 53 节 并行委派两项子任务

把算术核对交给 `math`，把本机时间查询交给 `calendar`。两项相互独立，可以一起开始，各自产出结果。

## 跟做路线

1. **开跑前**　先跑通第 52 节的单次委派。用课文同步屏障演示两个固定子任务。
2. **读源码时**　同时观察两个开始点、结果列表顺序和共享审批如何执行。
3. **学完后**　能从屏障证明任务重叠执行，并区分执行顺序和结果排列顺序。

## 本节讲解内容

- 观察两项子任务如何同时发出，以及结果如何按提交顺序返回。
- 对照 Java 的 `ExecutorService`、`Future` 和 `CompletionService` 理解 Python 线程池。
- 解释为何工具审批和共享调用额度要各用一把锁。

## 功能是怎么跑起来的

主模型调用 `delegate_tasks`，按顺序提供两项独立任务。权限为 `ask` 时，先在一个预览里确认完整批次，然后线程池各起一个任务。终端分别显示运行中、完成或失败。单项抛出 `ModelError` 时，程序保留该项的失败原因，同时等待另一项的结果。

进度按完成顺序显示，终端明细和交给主模型的结果按提交顺序保留。这个过程在当前对话轮次中等待两项结束，最后保存主模型的汇总。用于长期执行和恢复的 `/tasks` 后台队列走另一条链路。

## 核心代码位置

| 阅读顺序 | 位置 | 关注点 |
| --- | --- | --- |
| 1 | [delegation.py](../../../stepbot/agents/delegation.py) 的 `delegate_batch()` | 验证两项参数并确认批次 |
| 2 | [delegation_batch.py](../../../stepbot/agents/delegation_batch.py) 的 `run_batch()` | 提交线程、收集异常、锁住共享操作 |
| 3 | [activity.py](../../../stepbot/tools/activity.py) 和 [tui.py](../../../stepbot/cli/tui.py) | 逐项显示进度和结果，TUI 将长结果放进可滚动区域 |
| 4 | [test_delegation.py](../../../tests/test_delegation.py) | 用线程屏障证明重叠执行，并验证部分失败和审批串行 |

## 核心代码逐段讲解

下面是简化后的提交和收集过程。源码还包含进度回调，并为线程复制追踪上下文。

```python
pending = {
    workers.submit(copy_context().run, assignment.run, child_context): number
    for number, assignment in enumerate(assignments, 1)
}
for future in as_completed(pending):
    number = pending[future]
    try:
        results[number] = {"status": "completed", **future.result()}
    except ModelError as error:
        results[number] = {"status": "failed", "error": str(error)}
```

`as_completed()` 让先完成的任务先报告。最后按编号读取 `results`，保证顺序可预测。多个子 Agent 可能同时要求确认，`approval_lock` 保证终端每次只处理一个。`budget_lock` 保护共享调用额度的「读取、比较、扣减」这一组动作，避免两个线程同时认为额度足够。两个锁各管一件事，等待人确认期间，另一个线程仍能处理自己的模型请求。

## Python 语法专题

- `enumerate(assignments, 1)` 同时产生编号和任务，编号从 1 起。`for number, assignment in ...` 将元组解包到两个变量。
- `{"status": "completed", **future.result()}` 把原字典展开到新字典，类似 Java 先构造新 Map 再调用 `putAll()`。若键重复，右侧后写的值生效。
- `future.result()` 将子线程异常重新抛给读取结果的线程，类似 Java 用 `Future.get()` 发现任务异常。`except ModelError` 位于单次收集内，其他任务还能继续汇总。
- `with lock` 进入时加锁，异常退出也会释放。`copy_context()` 为每次提交复制当前追踪信息，让并行请求仍归到同一轮。

## 最小可运行示例

保存为项目根目录的 `demo_53.py`，运行 `uv run python demo_53.py`。它直接使用本项目的批次执行器，靠 `Barrier` 确认两个线程都已开始。

```python
from threading import Barrier
from time import sleep
from types import SimpleNamespace

from stepbot.agents.delegation_batch import run_batch
from stepbot.model import ModelError
from stepbot.tools.types import ToolContext

both_started = Barrier(2, timeout=5)

def math_task(_context):
    both_started.wait()
    return {"agent": "math", "reply": "740.7"}

def calendar_task(_context):
    both_started.wait()
    raise ModelError("演示：日历模型不可用")

assignments = [
    SimpleNamespace(agent=SimpleNamespace(name="math"), run=math_task),
    SimpleNamespace(agent=SimpleNamespace(name="calendar"), run=calendar_task),
]
results = run_batch(assignments, ToolContext(wait=sleep, approve_tool=None, report_progress=print))
assert [item["status"] for item in results] == ["completed", "failed"]
print(results)
```

两项的完成提示先后顺序可能不同。最终列表顺序固定为 math 的成功和 calendar 的失败。

## StepBot 动手练习与参考答案

1. 沿用第 52 节权限配置，再设置 `STEPBOT_TOOL_DATETIME=allow` 并重启。在终端说「请调用 `delegate_tasks`，让 math 核对 123.45 × 6，让 calendar 查询本地时间和时区，分别汇总」。
2. 确认批次后，预期看到 `740.7` 和带时区偏移的本地时间。查看哪项先完成，并比较最后明细展示顺序。
3. 可把 `agents.toml` 里 calendar 的 `profile` 临时改成未配置的 `missing_calendar_demo`，重启后重跑。预期该项报告缺少模型配置，math 的结果仍在。做完恢复到原模型配置。

[上一课](../phase-6/52-specialist-delegation.md) · [返回学习目录](../README.md) · [下一课](../phase-6/54-rabbitmq-dispatch.md) · 功能提交 `a0a1dca`
