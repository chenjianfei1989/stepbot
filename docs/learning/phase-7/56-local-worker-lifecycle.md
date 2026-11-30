# 第 56 节 本地常驻运行与正常退出

用 `--worker` 启动 StepBot，它会持续处理已保存的重复提醒和后台任务。结束一天的练习时，按 Ctrl+C 让正在处理的任务先收尾。

## 跟做路线

1. **开跑前**　先做第 48–49 节。可以先用信号示例观察退出处理；真实常驻演练需要同一工作目录和 MySQL。
2. **读源码时**　从 Ctrl+C 跟踪停止标记，比较待领取任务和运行中任务如何收尾。
3. **学完后**　能用任务状态或测试断言证明常驻进程停止领取，并指出未完成任务随后如何恢复。

## 本节讲解内容

- 对照普通对话与 `--worker`，看两种模式怎样共用持久化队列。
- 跟踪退出信号、停止领取、写回结果和关闭扩展服务的顺序。
- 理解 `nonlocal`、上下文管理器和 `Thread.join()`。

## 功能是怎么跑起来的

启动入口先装配模型、重复提醒和后台问答队列。常驻模式加载启用的扩展后台服务，随后启动两个调度线程，在主线程等待退出请求。它无需输入对话，也不创建聊天会话。任务与重复计划通过 MySQL 同其他进程共享。后台问答按启动的工作目录和模型配置领取，一次性提醒仍在创建它的进程中。

收到 Ctrl+C 后，信号处理器设置退出标志。主循环随后通知任务线程停止领取，同时停止重复提醒调度。正在生成的回复先尝试写回，新任务继续排队。若领取请求已经发出、但在退出通知之后才返回，该条任务会释放租约并重新排队。扩展服务最后退出。收到停止提示后，进程以正常状态结束。

## 核心代码位置

| 阅读顺序 | 位置 | 关注点 |
| --- | --- | --- |
| 1 | [arguments.py](../../../stepbot/cli/arguments.py) 与 [app.py](../../../stepbot/cli/app.py) 的 `_load_background_jobs()` | 互斥启动模式和共用的后台任务组件 |
| 2 | [worker_mode.py](../../../stepbot/cli/worker_mode.py) 的 `_stop_on_signal()`、[background_jobs.py](../../../stepbot/cli/background_jobs.py) 的 `run_background_jobs()` | 把信号转成停止请求，统一对话和常驻进程的收尾顺序 |
| 3 | [worker.py](../../../stepbot/tasks/worker.py) 的 `request_stop()`、`_work()` 和 [store.py](../../../stepbot/tasks/store.py) 的 `requeue()` | 待领取与正在运行任务的退出处理 |
| 4 | [test_worker_mode.py](../../../tests/test_worker_mode.py) | 验证提醒触发、保存任务、停止扩展的时序 |

## 核心代码逐段讲解

信号处理器只改外层变量，实际收尾交给主循环。

```python
stopping = False

def request_stop(_signum: int, _frame: object) -> None:
    nonlocal stopping
    stopping = True
```

`_stop_on_signal()` 将处理器装到 SIGINT 和 SIGTERM，并在支持的平台上处理 SIGBREAK。退出上下文时恢复之前的处理器。常驻模式每次等待 0.2 秒后重新检查停止标志，普通对话则可通过 `/exit` 退出。两种入口都交给 `run_background_jobs()` 调用 `tasks.request_stop()` 和 `recurring.request_stop()`。先通知两个线程，再用 `join()` 等待线程实际结束，最后关闭扩展服务。

## Python 语法专题

- 内层函数默认将被赋值的名字视为自身局部变量。`nonlocal stopping` 指明要更新外层函数里的变量。Java 中可用 `AtomicBoolean` 或持有状态的对象让闭包修改状态。
- `yield lambda: stopping` 把一个可调用对象交给外部。每次调用时读取当前变量值，因此信号到达后会从 `False` 变成 `True`。
- `with A(), B():` 按从左到右的顺序进入，退出时反过来。可以类比 Java 的 try-with-resources 按管理对象声明顺序的反序释放资源。
- `Event.set()` 通知线程该结束了，`join()` 等待线程返回。两个步骤连起来才能确认服务收尾完成。

## 最小可运行示例

保存为项目根目录的 `demo_56.py`，运行 `uv run python demo_56.py`。程序用实际的信号上下文给自己发一次 SIGINT，并检查退出时是否恢复原处理器。

```python
import signal
from stepbot.cli.worker_mode import _stop_on_signal

previous = signal.getsignal(signal.SIGINT)
with _stop_on_signal() as stopping:
    assert stopping() is False
    signal.raise_signal(signal.SIGINT)
    assert stopping() is True
    print("收到退出请求")

assert signal.getsignal(signal.SIGINT) == previous
print("已恢复原信号处理器")
```

预期依次看到两行提示。示例只观察信号处理。真实任务保存顺序可运行 `uv run python -m unittest discover -s tests -p test_worker_mode.py` 验证。

## StepBot 动手练习与参考答案

1. 在普通对话里输入 `/schedule every 10 常驻模式练习`，记下 `R` 编号，退出对话。在同一工作目录启动 `uv run python main.py --worker`。
2. 等十几秒，打开另一个终端运行普通 StepBot，输入 `/schedule show R1`，替换成实际编号。预期已产生触发记录。若做后台问答练习，两个进程须使用同一模型配置，任一进程都可能成功领取任务。
3. 回到常驻终端，按 Ctrl+C 并等待「常驻进程已停止」。若退出时还有任务在排队，重启后可继续领取。最后用 `/schedule cancel R1` 取消练习计划。

[上一课](../phase-7/55-structured-runtime-logs.md) · [返回学习目录](../README.md) · [下一课](../phase-7/57-container-self-hosting.md) · 功能提交 `ec0ca34`
