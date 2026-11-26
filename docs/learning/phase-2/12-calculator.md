# 第 12 节 注册并调用内置计算器

从模型的工具请求追踪到 Python 函数，再跟踪结果怎样回到模型。

## 读懂源码

- 工具定义通过 JSON Schema 描述参数和枚举。用户说「乘以」时，模型可以生成 `operation: multiply`，Python 通过 `OPERATIONS` 将它映射到 `operator.mul`。
- `Decimal` 从字符串解析十进制数，可以对照 Java 的 `BigDecimal`。这里先校验字符串和动作，再调用运算函数。
- 模型先返回带调用 ID 的 `tool_calls`。程序执行后发送 `role: tool` 的结果消息，`tool_call_id` 与原请求对应。

[tools.py](../../../stepbot/tools.py) · [model.py](../../../stepbot/model.py) · [chat.py](../../../stepbot/chat.py)

## 最小练习

```python
import json
from stepbot.tools import CALCULATOR, ToolRegistry

call = {
    "id": "demo-1", "type": "function",
    "function": {"name": "calculator", "arguments": json.dumps({
        "operation": "multiply", "left": "37", "right": "59",
    })},
}
assert ToolRegistry(CALCULATOR).run(call) == {"result": "2183"}
```

不调用远程模型，也能看到注册表如何执行同一份工具参数。

## 在 StepBot 中验证

把例子中的 `operation` 改为 `乘以`，观察工具返回的错误。再把配置开关打开，让真实模型听到中文后执行一次，比较两处 `operation` 的值。

[返回学习目录](../README.md) · 功能提交 `8eeb3ea`
