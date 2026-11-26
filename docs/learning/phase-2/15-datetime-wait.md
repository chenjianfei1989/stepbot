# 第 15 节 日期时间与可中止的限时等待

理解本机时钟、时区偏移和可中止等待的实现。

## 读懂源码

- `datetime.now().astimezone()` 生成带本机时区的时间，`isoformat()` 保留数值偏移，可以对照 Java 的 `OffsetDateTime`。
- 等待只接受范围内的整数秒。Python 中 `bool` 是 `int` 的子类，因此代码用 `type(seconds) is int` 排除 `True` 和 `False`。
- 交互轮次用 `Event.wait()` 等待，可被中止信号提前唤醒。环境变量决定工具开关和单次等待的上限。

[tools.py](../../../stepbot/tools.py) · [chat.py](../../../stepbot/chat.py) · [config.py](../../../stepbot/config.py)

## 最小练习

```python
from datetime import datetime
from threading import Event

now = datetime.now().astimezone()
assert now.utcoffset() is not None
stop = Event()
stop.set()
assert stop.wait(timeout=10)
```

时间带时区偏移。事件已经设置时，等待立即结束。

## 在 StepBot 中验证

启用日期时间和等待工具，配置等待上限为 2 秒。分别请求查时间和等 1 秒，再观察超限请求如何得到工具错误或模型提示。可在 `ToolRegistry.run()` 中断点确认实际参数。

[返回学习目录](../README.md) · 功能提交 `f257441`
