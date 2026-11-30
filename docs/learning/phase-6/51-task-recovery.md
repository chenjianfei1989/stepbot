# 第 51 节 用租约恢复中断的后台任务

进程被强制关掉时，MySQL 里最后的状态可能仍是「运行中」。这节看 StepBot 怎样判断旧进程已经失去任务，以及新的进程如何接手。

## 跟做路线

1. **开跑前**　先做第 49–50 节。先模拟时钟，真实恢复使用专门的测试任务。
2. **读源码时**　记录第 44、45、46 秒的有效期与领取版本，把示例判断对回 `claim()` 和 `finish()`。
3. **学完后**　能说明到期前谁能写、到期时旧领取为何失效，以及恢复后为何沿用任务 ID。

## 本节讲解内容

- 区分任务编号、领取版本和租约截止时间。
- 用心跳和条件更新实现恢复，观察正在正常执行的进程如何保持租约有效。
- 理解 `with`、`yield`、闭包和线程之间的 `Event`。

## 功能是怎么跑起来的

租约表示某次领取在什么时间前有效。领取时，MySQL 时钟为任务设置 45 秒的有效期，并增加版本。正在执行的进程每 5 秒续租一次。续租由独立线程进行，模型暂时没有发回内容时也能续租。

强制退出让心跳停止。最后一次续租满 45 秒后，同一工作区、同一模型配置的 StepBot 可以重新领取。每次领取产生新版本，旧进程即使重新连上数据库，也无法用旧版本提交进度或结果。已完成、已失败和已取消的任务不会进入这条恢复路径。

恢复会从头发起模型请求，沿用原问题和已经保存的补充说明。尚未写回数据库的回复片段会丢弃，因此同一个问题可能再次发送给模型。正常 `/exit` 会先等待正在处理的任务收尾，适合演示强制退出的场景是专门创建的测试任务。

## 核心代码位置

| 阅读顺序 | 位置 | 关注点 |
| --- | --- | --- |
| 1 | [store.py](../../../stepbot/tasks/store.py) 的 `_CLAIMABLE` 和 `TaskStore.claim()` | 判断是否可以领取，创建有效期并递增版本 |
| 2 | 同文件的 `_ACTIVE_CLAIM`、`renew_lease()` 和 `finish()` | 是否仍持有版本及有效租约 |
| 3 | [worker.py](../../../stepbot/tasks/worker.py) 的 `_run_task()` 和 `_keep_lease()` | 把续租线程的生命周期绑定到任务执行 |
| 4 | [test_task_queue.py](../../../tests/test_task_queue.py) 的 `test_expired_claim_is_recovered_once_and_keeps_saved_results()` | 模拟时钟推进和两个进程竞争 |

## 核心代码逐段讲解

下面摘出 `_keep_lease()` 中续租线程的主体。

```python
def heartbeat() -> None:
    while not stop.wait(_HEARTBEAT_SECONDS):
        try:
            if not self.store.renew_lease(task):
                lost.set()
                return
        except SessionError:
            continue
```

`stop.wait()` 因超时返回 `False`，循环就尝试续租。若任务结束，外层通过 `stop.set()` 唤醒心跳线程，它会离开循环。数据库连接暂时不可用时，代码等待下一轮再试。数据库恢复后，如果租约已到期，续租仍会失败，后台会将这次执行视为中断。

## Python 语法专题

- `while not stop.wait(5)` 中 `not` 反转布尔结果。把它展开为「每等 5 秒，若没有收到停止信号就继续」更容易读。
- 内层 `heartbeat()` 可以读取外层的 `stop`、`lost` 和 `task`。这叫闭包。这里只调用 `Event` 的方法，变量绑定本身没有重新赋值，所以不需要 `nonlocal`。
- `@contextmanager` 允许在 `yield` 前后编写进入和退出操作。退出时会在 `finally` 里通知续租线程停止，再执行 `join()`。Java 可以用 `AutoCloseable` 封装同类生命周期。

## 最小可运行示例

保存为项目根目录的 `demo_51.py`，运行 `uv run python demo_51.py`。用整数模拟数据库时钟，无需等待 45 秒。

```python
def may_write(current_version: int, claimed_version: int, now: int, expires: int) -> bool:
    return current_version == claimed_version and now < expires

# 第 1 版租约覆盖 [0, 45)，恢复后第 2 版续到第 90 秒。
assert may_write(current_version=1, claimed_version=1, now=44, expires=45)
assert not may_write(current_version=1, claimed_version=1, now=45, expires=45)
assert not may_write(current_version=2, claimed_version=1, now=46, expires=90)
assert may_write(current_version=2, claimed_version=2, now=46, expires=90)
print("只有持有有效租约的版本才能写回")
```

把四个断言对回下表，再打开 [store.py](../../../stepbot/tasks/store.py) 搜索 `_ACTIVE_CLAIM`，确认写回时两个条件如何同时生效。

| 时间 | 数据库的领取版本 | 尝试写回的版本 | 预期 |
| --- | --- | --- | --- |
| 44 秒 | 1 | 1 | 写回允许，租约还有 1 秒 |
| 45 秒 | 1 | 1 | 写回拒绝，已到截止时间 |
| 46 秒 | 2 | 1 | 写回拒绝，版本已经变更 |
| 46 秒 | 2 | 2 | 写回允许，新租约有效 |

## StepBot 动手练习与参考答案

1. 先完成一条短任务，再提交一条需要较长回复的练习任务。记下两个 `T` 编号，确认第二条显示「运行中」。
2. 强制关闭只用于练习的 StepBot 进程，用相同工作目录和模型配置重启。查询两条任务。预期第一条保留原结果，第二条在租约到期后用原编号重新执行。
3. 不想手动关闭进程时，用 `uv run python -m unittest discover -s tests -p test_task_queue.py -k expired_claim`。测试会推进模拟时钟，然后用两个存储对象竞争同一条任务，检查只有一个领取成功。

[上一课](../phase-6/50-background-task-controls.md) · [返回学习目录](../README.md) · [下一课](../phase-6/52-specialist-delegation.md) · 功能提交 `ec46608`
