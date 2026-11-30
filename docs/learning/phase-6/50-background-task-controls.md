# 第 50 节 追加后台任务说明和取消任务

后台问答提交后，发现需要补一句要求时可以沿用原编号追加说明。任务也可以取消。关键在于旧线程随后返回的内容怎样处理。

## 跟做路线

1. **开跑前**　先会提交和查询第 49 节的任务。每次用新任务对照追加与取消。
2. **读源码时**　将同一个编号的变更对回存储层原子更新，再检查旧领取的结果能否写回。
3. **学完后**　能用状态和补充文字解释最终保留了什么，并证明取消的结果不会被旧操作覆盖。

## 本节讲解内容

- 查看排队、运行、重新排队和取消之间的状态变化。
- 理解 `revision` 如何保护状态更新和最终结果。
- 读懂 `split(maxsplit=...)`、SQL 参数元组和 `rowcount`。

## 功能是怎么跑起来的

`/tasks append` 在一次数据库更新中拼接正文、增加版本号，把任务状态设回 `queued`，并清空接收进度和租约。原 `T` 编号继续有效。重新领取后从头生成，使用原问题和所有补充说明。正文合计最多 8000 个字符。

`/tasks cancel` 将排队或运行中的任务设为 `cancelled`，也会清空租约。已经完成或失败的任务保留原结果。取消或追加先更新数据库。旧线程之后检查到租约失效时会停止读取，网络正在等待时可能要等下一批数据或超时，最终写回仍会受数据库条件限制。

## 核心代码位置

| 阅读顺序 | 位置 | 关注点 |
| --- | --- | --- |
| 1 | [commands.py](../../../stepbot/tasks/commands.py) 的 `parse_tasks_command()` 和 `manage_tasks()` | 把任务编号和带空格的补充文字拆开 |
| 2 | [worker.py](../../../stepbot/tasks/worker.py) 的 `append()` 和 `cancel()` | 参数检查、唤醒和终端提示 |
| 3 | [store.py](../../../stepbot/tasks/store.py) 的 `append()`、`cancel()` 和 `finish()` | 原子更新以及旧结果的写回条件 |
| 4 | [test_task_queue.py](../../../tests/test_task_queue.py) 的 `test_append_keeps_new_claim_and_cancel_rejects_old_writes()` | 验证旧版本不能污染新状态 |

## 核心代码逐段讲解

`TaskStore.finish()` 把状态和结果写入同一行，其中 `_ACTIVE_CLAIM` 会核对工作区、任务编号、版本、运行状态和租约有效期。

```python
cursor.execute(
    "UPDATE stepbot_background_tasks SET state = %s, outcome = %s, lease_until = NULL "
    f"WHERE {_ACTIVE_CLAIM}",
    (state, outcome, self._workspace, task.id, task.revision),
)
return cursor.rowcount == 1
```

假设任务 `T7` 由旧线程领取后版本是 1。追加说明会把版本加到 2 并重新排队。再次领取后版本变成 3。即使旧线程在此时拿到回复，它仍会带上手里的版本 1 去匹配，更新行数为 0。取消时则因为状态和租约条件失效，旧版本也无法写回。

## Python 语法专题

- `split(maxsplit=2)` 最多切两次，余下部分原样保留。处理 `append` 时再用 `split(maxsplit=1)` 分开编号与正文，内部空格不会逐个拆散。
- `(state, outcome, ...)` 是按位置提供的参数元组，类似 Java 给 `PreparedStatement` 的占位符逐个绑定参数。拼接进 SQL 的只有本模块定义的条件，任务数据走参数。
- `cursor.rowcount == 1` 已是布尔表达式，可直接返回。入口可用这个结果判断是否真正更新了一行。

## 最小可运行示例

保存为项目根目录的 `demo_50.py`，运行 `uv run python demo_50.py`。用本项目的解析器观察文本保留方式。

```python
from stepbot.tasks.commands import parse_tasks_command

request = parse_tasks_command("/tasks append T7 请用 Java  Iterator 作对比")
assert request is not None
action, identifier, instruction = request
print(action, identifier)
print(repr(instruction))
assert "Java  Iterator" in instruction
```

预期输出 `append T7` 以及带两个连续空格的补充文字。`repr()` 返回便于核对细节的字符串表示。

## StepBot 动手练习与参考答案

1. 提交 `/tasks submit 用五个例子介绍 Python 生成器`。记下编号后尽快输入 `/tasks append T1 请用 Java 的 Iterator 作对比`，再查询同一个编号。
2. 提交第二条练习，立即执行 `/tasks cancel T2`。预期查询显示「已取消」。如果模型已经答完，终端会提示任务已结束。另开一个终端时也可用同一工作目录查询。
3. 想稳定看到竞争结果，运行 `uv run python -m unittest discover -s tests -p test_task_queue.py -k append`。测试用可控的模型流和数据库状态验证追加、换版、取消以及迟到写入。

[上一课](../phase-6/49-background-task-queue.md) · [返回学习目录](../README.md) · [下一课](../phase-6/51-task-recovery.md) · 功能提交 `15f7d5d`
