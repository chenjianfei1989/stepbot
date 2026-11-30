# 第 45 节 订阅问答和工具事件

## 跟做路线

1. **开跑前**　先做第 44 节，启用示例事件日志扩展。用一轮测试问答对照日志。
2. **读源码时**　把日志的 `turn_started`、`tool_finished`、`turn_saved` 对回发布位置。
3. **学完后**　能解释拒绝工具时为何仍有完成事件，以及问答什么时候才有保存事件。

## 本节讲解内容

- 让 Python 扩展通过 `register_events()` 订阅会话事件。
- 从独立日志判断一轮有没有调用工具、有没有成功保存。

## 功能是怎么跑起来的

StepBot 在一轮进入问答时发出 `turn_started`，取得顶层工具处理结果后发出 `tool_finished`，整轮保存后发出 `turn_saved`。事件按订阅顺序同步交给扩展。示例把时间和元数据写到独立 JSONL 文件，终端照常展示对话。

## 核心代码位置

| 阅读位置 | 负责的工作 |
| --- | --- |
| [chat.py](../../../stepbot/conversation/chat.py) | 发布问答开始和保存完成事件。 |
| [tool_turn.py](../../../stepbot/conversation/tool_turn.py) | 发布工具执行完成事件。 |
| [events.py](../../../stepbot/extensions/events.py) | 定义事件对象和订阅分派。 |
| [event_logger.py](../../../extensions/event_logger.py) | 订阅事件并追加 JSONL。 |
| [loader.py](../../../stepbot/extensions/loader.py) | 检查事件名称和回调类型。 |

## 核心代码逐段讲解

```python
def register_events() -> dict[EventName, EventCallback]:
    return {"turn_started": _record, "tool_finished": _record, "turn_saved": _record}
```

字典的值是函数本身。分派器匹配事件名后调用函数，传入 `ExtensionEvent`。监听三个事件可以共用同一个记录函数。单个回调的普通异常由分派器隔离。

## Python 语法专题

- 把 `_record` 放进字典属于传递函数，可类比 Java 用 `Map<EventName, Consumer<Event>>` 保存方法引用。
- `asdict(event)` 把 dataclass 的字段转成字典。日志用 `**asdict(event)` 展开这些键值，再加上时间字段。
- JSONL 每行是一条 JSON，适合边运行边追加，也便于只读取最近几条。

## 最小可运行示例

在 `.env` 设置 `STEPBOT_PYTHON_EXTENSIONS=text_stats,event_logger`，重启后按第 44 节执行一次文本统计。对话完成后在 PowerShell 运行：

```powershell
Get-Content -Encoding UTF8 .stepbot-logs/extension-events.jsonl -Tail 3
```

若本轮只调用一次工具，预期依次看到 `turn_started`、`tool_finished` 和 `turn_saved`。工具事件里的 `success` 在批准并成功执行时为 `true`。样例记录事件名、会话 ID 和工具状态。

## StepBot 动手练习与参考答案

再发一次同样的请求，在审批时输入 `n`。`tool_finished` 仍会记录，因为已得到拒绝这一处理结果，`success` 为 `false`。如果后续模型回复正常保存，日志仍会出现 `turn_saved`。

[上一课](../phase-5/44-python-extensions.md) · [返回学习目录](../README.md) · [下一课](../phase-5/46-extension-background-services.md) · 功能提交 `7b93f52`
