# 第 46 节 随 StepBot 启停扩展后台服务

## 跟做路线

1. **开跑前**　先能运行普通会话；可以先跑服务生命周期测试。
2. **读源码时**　跟踪启动、心跳和退出清理，比较立即退出与等待几秒退出时的日志。
3. **学完后**　能指出代码如何请求线程停止并等待退出，且退出后本次运行不再写心跳。

## 本节讲解内容

- 用 `register_services()` 注册服务工厂和生命周期。
- 查看心跳日志，验证线程随会话启动并在退出时结束。

## 功能是怎么跑起来的

对话入口完成初始化后，依次进入扩展服务的上下文。普通终端、TUI 和单次问答都运行在这个上下文中。退出时按反序关闭。某个服务启动失败时，之前已启动的服务也会关闭。示例服务用后台线程周期性记录心跳。

## 核心代码位置

| 阅读位置 | 负责的工作 |
| --- | --- |
| [heartbeat.py](../../../extensions/heartbeat.py) | 启动线程、定时记录心跳并等待线程退出。 |
| [services.py](../../../stepbot/extensions/services.py) | 用 `ExitStack` 管理多个服务。 |
| [app.py](../../../stepbot/cli/app.py) | 把会话运行包在服务生命周期内。 |
| [test_extension_services.py](../../../tests/test_extension_services.py) | 验证正常退出、中断和部分启动失败。 |

## 核心代码逐段讲解

```python
worker.start()
try:
    yield
finally:
    stop.set()
    worker.join()
    _record("stopped")
```

`yield` 时 StepBot 进入会话运行。`finally` 先通知线程停下，再等待线程返回，最后记录停止。线程用 `stop.wait(2)` 等待下一次心跳。收到停止信号会立刻唤醒，无需等满两秒。

## Python 语法专题

- `@contextmanager` 把有一次 `yield` 的生成器变成上下文管理器，可对照 Java 的 `AutoCloseable`。进入时执行到 `yield`，退出时继续运行清理代码。
- `ExitStack` 适合运行时才知道有多少服务的场景。每进入一个上下文，就把对应清理步骤压栈。
- `threading.Event` 表示线程间共享的停止信号，`Thread.join()` 等待线程结束，和 Java 的 `Thread.join()` 用途相同。

## 最小可运行示例

在 `.env` 设置 `STEPBOT_PYTHON_EXTENSIONS=heartbeat`，运行 `uv run python main.py`。看到 `你：` 后等约 3 秒，再输入 `/exit`。在 PowerShell 查看：

```powershell
Get-Content -Encoding UTF8 .stepbot-logs/extension-heartbeat.jsonl -Tail 3
```

核对本次运行有 `started`、至少一次 `heartbeat` 和最后的 `stopped`。日志是追加的，已有记录可以按时间区分。

## StepBot 动手练习与参考答案

启动后立即输入 `/exit`。如果会话不到两秒，本次运行可能只有 `started` 和 `stopped`。退出后等待几秒再查看文件，本次线程已经停止，文件不会因本次运行继续新增心跳。

[上一课](../phase-5/45-extension-events.md) · [返回学习目录](../README.md) · [下一课](../phase-6/47-one-time-reminders.md) · 功能提交 `62c9b89`
