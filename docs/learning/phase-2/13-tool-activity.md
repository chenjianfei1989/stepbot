# 第 13 节 显示工具开关和调用结果

区分工具已启用、工具实际执行、模型最终回答这三个状态。

## 读懂源码

- 工具开关决定是否把定义放入发给模型的请求。模型可以自己得出同样答案，所以数值一致时要看工具活动。
- `ToolActivity` 把工具名称和结果或错误交给终端。`@dataclass(frozen=True)` 会生成构造与比较等方法，并限制字段重新赋值。字典字段仍可变。
- 普通界面显示工具消息，TUI 在独立状态区显示活动，`--once` 将提示写到 stderr，便于 stdout 用于脚本。

[main.py](../../../main.py) · [tools.py](../../../stepbot/tools.py) · [chat.py](../../../stepbot/chat.py) · [tui.py](../../../stepbot/tui.py)

## 最小练习

```python
from stepbot.tools import ToolActivity

activity = ToolActivity("calculator", {"result": "2183"})
assert "2183" in str(activity)
failed = ToolActivity("calculator", {"error": "除数不能为零"})
assert "除数不能为零" in str(failed)
```

同一个显示入口能为成功和失败生成可读的提示。

## 在 StepBot 中验证

分别以 `STEPBOT_TOOL_CALCULATOR=false` 和 `true` 重启，问「如果有计算器就调用它，算 37 乘 59」。观察两种模式的最终数值与工具提示。

[返回学习目录](../README.md) · 功能提交 `ece6677`
