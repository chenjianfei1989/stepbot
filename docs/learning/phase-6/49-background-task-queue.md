# 第 49 节 持久化后台问答队列

把需要较长回复的问题交给后台线程，拿到 `T` 编号后继续聊天，再用编号查看结果。

## 跟做路线

1. **开跑前**　先区分第 47 节的本地提醒和本节的后台问答。真实队列需要模型、MySQL。
2. **读源码时**　记下一个 `T` 编号，按同一个编号追踪提交、领取和写回。
3. **学完后**　能指出等待后台答复时为何仍可接收前台输入，以及重开后从哪里读回结果。

## 本节讲解内容

- 追踪从提交、领取到保存结果的生命周期。
- 理解为什么后台问答只拿到一条独立的问题，以及它如何与前台聊天并行。
- 用 Java 的任务队列和唤醒机制理解 `Event`、生成器和 `closing()`。

## 功能是怎么跑起来的

`/tasks submit` 先把问题保存到 MySQL，再通知后台线程。默认线程从当前工作区、当前模型配置的待办中领取任务。这次启动没有工作时会等待一个唤醒事件，并定期重新查库，因而也能发现另一个进程提交的任务。

模型生成过程中，收到第一段文本后会标记「正在接收模型回复」。回复完整收齐后一次写入 MySQL。出现模型错误时，任务记录保存失败原因。`/tasks list` 展示工作区最近 20 条记录，`/tasks show` 展示某条任务的详细信息。任务用独立消息列表处理，若需要背景，要写在提交正文里。

## 核心代码位置

| 阅读顺序 | 位置 | 关注点 |
| --- | --- | --- |
| 1 | [chat.py](../../../stepbot/conversation/chat.py) 的 `local_data_command()` 和 [commands.py](../../../stepbot/tasks/commands.py) 的 `manage_tasks()` | 把终端指令交给本地队列 |
| 2 | [worker.py](../../../stepbot/tasks/worker.py) 的 `TaskQueue.submit()`、`_work()` 和 `_generate()` | 保存、唤醒、生成 |
| 3 | [store.py](../../../stepbot/tasks/store.py) 的 `TaskStore.claim()` 和 `finish()` | 领取记录和写回结果 |
| 4 | [test_task_queue.py](../../../tests/test_task_queue.py) | 验证后台生成时仍可聊天，重开存储可读取结果 |

## 核心代码逐段讲解

提交动作只完成持久化和唤醒，模型调用在另一条线程中进行。

```python
identifier = self.store.add(self._profile, prompt)
log_task_change("task_submitted", identifier)
self._wake.set()
return identifier
```

后台请求只发 `[{"role": "user", "content": task.prompt}]`。流式生成时把每个片段追加到列表，最终以 `"".join(chunks)` 合并。MySQL 中的领取、版本和租约条件会在后两节展开。

## Python 语法专题

- `Event.set()` 设置标志并唤醒等待线程，`wait(timeout)` 最多等指定秒数。`Event` 表示有工作或状态变化，任务本身仍在数据库。连续提交两个任务也可以安全地合并为一次唤醒。
- `with closing(generator)` 在退出时调用生成器的 `close()`，即使读取被打断也能清理流。Java 中持有连接或流时，可以用 try-with-resources 管理同一类资源。
- `ClaimedTask` 是领取时产生的数据类实例，`task.prompt` 与 `task.revision` 直接读取它的字段。它可以类比 Java 的 record，用来在存储层与执行线程之间传递这次领取的信息。

## 最小可运行示例

保存为项目根目录的 `demo_49.py`，运行 `uv run python demo_49.py`。用可控制的线程事件观察「后台在等，主线程可以继续」。

```python
from threading import Event, Thread

submitted = Event()
allow_finish = Event()

def generate() -> None:
    if submitted.wait(2) and allow_finish.wait(2):
        print("后台：生成完毕")

worker = Thread(target=generate)
worker.start()
submitted.set()
print("前台：已收到任务编号，可以继续聊天")
allow_finish.set()
worker.join()
```

预期先看到前台提示，然后看到后台生成完毕。示例用线程演示顺序。StepBot 中还有数据库和模型请求。

## StepBot 动手练习与参考答案

1. 在 `你：` 后输入 `/tasks submit 请用三个短例子说明 Python 生成器与 Java Iterator 的联系`，记下返回的 `T` 编号。
2. 立即输入一条普通聊天消息，再用 `/tasks list` 和 `/tasks show T1` 查看任务，把 `T1` 换成实际编号。模型很快时可能直接看到「已完成」，终端无须先等后台任务结束。
3. 退出后从同一工作目录重启，用原编号查询。预期问题和结果仍在。确定性并行验证可运行 `uv run python -m unittest discover -s tests -p test_task_queue.py -k foreground`。

[上一课](../phase-6/48-recurring-reminders.md) · [返回学习目录](../README.md) · [下一课](../phase-6/50-background-task-controls.md) · 功能提交 `3fb0818`
