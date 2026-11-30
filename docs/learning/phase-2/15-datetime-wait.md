# 第 15 节 日期时间与可中止的限时等待

理解本机时钟、时区偏移和可中止等待的实现。

## 跟做路线

1. **开跑前**　先做第 12 节。从本地示例开始，联调时再开启日期和等待工具。
2. **读源码时**　对照一次合法等待与一次超限请求，在注册表检查实际参数。
3. **学完后**　能区分等待完成、参数超限和主动取消三种结束原因。

## 本节讲解内容

- `datetime.now().astimezone()` 生成带本机时区的时间，`isoformat()` 保留数值偏移，可以对照 Java 的 `OffsetDateTime`。
- 等待只接受范围内的整数秒。Python 中 `bool` 是 `int` 的子类，因此代码用 `type(seconds) is int` 排除 `True` 和 `False`。
- 交互轮次用 `Event.wait()` 等待，可被中止信号提前唤醒。环境变量决定工具开关和单次等待的上限。

## 功能是怎么跑起来的

模型请求当前日期时间时，工具读取本机时钟与时区偏移。请求等待时，工具先校验整数秒和配置上限，再调用当前会话提供的等待函数。交互模式可以被中止信号提前唤醒。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | _current_datetime()、_wait_seconds() 和等待工具注册 | [builtin.py](../../../stepbot/tools/builtin.py) · [registry.py](../../../stepbot/tools/registry.py) |
| 2 | TurnControl.wait()，看中止信号如何唤醒等待 | [turn.py](../../../stepbot/conversation/turn.py) |
| 3 | parse_wait_limit()，看配置上限如何验证 | [config.py](../../../stepbot/config.py) |

## 核心代码逐段讲解

### 1. 读取带本机时区的当前时间

当前源码 [builtin.py](../../../stepbot/tools/builtin.py)

```python
def _current_datetime(arguments: dict[str, object], _context: ToolContext) -> str:
    """读取运行机器的当前日期时间和时区偏移。"""
    if arguments:
        raise ToolError("日期时间工具不接受参数。")
    return datetime.now().astimezone().isoformat(timespec="seconds")
```

`now()` 取本机时间，`astimezone()` 补上时区信息，`isoformat(timespec="seconds")` 输出带偏移的日期时间文本。

### 2. 校验秒数后等待

当前源码 [builtin.py](../../../stepbot/tools/builtin.py)

```python
seconds = arguments.get("seconds")
# bool 是 int 的子类，精确检查类型可以拒绝 JSON 布尔值。
if arguments.keys() != {"seconds"} or type(seconds) is not int or not 1 <= seconds <= maximum:
    raise ToolError(f"等待时长必须是 1 到 {maximum} 之间的整数秒。")
context.wait(seconds)
return f"已等待 {seconds} 秒。"
```

运行时会再次校验模型参数。等候由 `context.wait(seconds)` 执行。终端在后台执行带控制信号的等待，可以从主界面请求中止。

## Python 语法专题

### 时区感知时间

可对照 Java 的 `OffsetDateTime` 理解数值偏移。`.astimezone()` 使用运行 StepBot 的机器的本地时区。报出的数值偏移有助于辨认所处时区。

### `type(x) is int` 与 `isinstance()`

Python 的 `bool` 是 `int` 的子类，`isinstance(True, int)` 会返回 `True`。这里要拒绝 JSON 的 `true`，所以直接要求精确的整数类型。

### `partial()` 预先绑定部分参数

注册等待工具时用 `partial(_wait_seconds, maximum=maximum)` 把上限固定下来，调用方只需给剩下的参数，可以类比 Java 里捕获上限的 lambda。

## 最小可运行示例

将下方独立示例保存为 `demo_15.py`。在项目根目录用 `uv run python demo_15.py` 运行。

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

## StepBot 动手练习与参考答案

启用日期时间和等待工具，配置等待上限为 2 秒。分别请求查时间和等 1 秒，再观察超限请求如何得到工具错误或模型提示。可在 `ToolRegistry.run()` 中断点确认实际参数。

**参考答案**

- 合法的等待请求会产生等待结果。如果模型真的提交超限秒数，工具会返回范围错误并且马上结束这次工具调用。
- 中止在等待过程中发生时，`TurnControl.wait()` 抛出 `TurnCancelled`，已中止的问答不会写入 MySQL。

[上一课](../phase-2/14-tool-loop.md) · [返回学习目录](../README.md) · [下一课](../phase-2/16-read-file.md) · 功能提交 `f257441`
