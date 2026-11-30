# 第 12 节 注册并调用内置计算器

从模型的工具请求追踪到 Python 函数，再跟踪结果怎样回到模型。

## 跟做路线

1. **开跑前**　先做本节本地例子。真实问答需模型支持工具调用，并启用计算器。
2. **读源码时**　将一个合法的 `operation` 改成无效值，对照注册、参数解析和计算结果。
3. **学完后**　能区分模型发来的参数、工具成功返回值和参数错误。

## 本节讲解内容

- 工具定义通过 JSON Schema 描述参数和枚举。用户说「乘以」时，模型可以生成 `operation: multiply`，Python 通过 `OPERATIONS` 将它映射到 `operator.mul`。
- `Decimal` 从字符串解析十进制数，可以对照 Java 的 `BigDecimal`。这里先校验字符串和动作，再调用运算函数。
- 模型先返回带调用 ID 的 `tool_calls`。程序执行后发送 `role: tool` 的结果消息，`tool_call_id` 与原请求对应。

## 功能是怎么跑起来的

程序启动时将已启用计算器的名称和参数定义加入模型请求。模型把「乘以」表达成 `multiply`，返回工具调用 ID 与 JSON 参数。注册表找到本地函数，校验后得到结果，然后会话层用相同 ID 把结果交给模型。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | CALCULATOR、_calculate()、ToolRegistry.run() | [builtin.py](../../../stepbot/tools/builtin.py) · [registry.py](../../../stepbot/tools/registry.py) |
| 2 | 工具调用结构 ToolCall 与 ToolFunction | [model.py](../../../stepbot/model.py) |
| 3 | `_append_tool_result()` 构造发给模型的工具结果 | [tool_turn.py](../../../stepbot/conversation/tool_turn.py) |

## 核心代码逐段讲解

### 1. 用字典保存运算函数

当前源码 [builtin.py](../../../stepbot/tools/builtin.py)

```python
OPERATIONS = {"add": add, "subtract": sub, "multiply": mul, "divide": truediv}
```

`mul` 和 `add` 这些名字本身就是函数对象。字典的值保存它们，运算参数到来之后才取出函数并调用。

### 2. 用 Decimal 执行模型选定的运算

当前源码 [builtin.py](../../../stepbot/tools/builtin.py)

```python
left = _decimal(arguments["left"])
right = _decimal(arguments["right"])
if operation == "divide" and right == 0:
    raise ToolError("除数不能为零。")
with localcontext() as context:
    context.prec = 128
    result = format(OPERATIONS[operation](left, right), "f")
return result.rstrip("0").rstrip(".") if "." in result else result
```

程序把两个参数转换为 `Decimal`，检查除数，再在精度为 128 的局部上下文里执行运算。格式化后的字符串会回到模型。

## Python 语法专题

### 把函数当作数据

`OPERATIONS[operation](left, right)` 可以拆成 `operation_fn = OPERATIONS[operation]` 和 `operation_fn(left, right)`。Java 中可用 `Map<String, BinaryOperator<BigDecimal>>` 表达类似分发表。

### 从字符串构造十进制数

`Decimal("0.1")` 保留十进制的 0.1，可以对照 `new BigDecimal("0.1")`。在工具里从字符串解析，避免先经过浮点数产生表示误差。

## 最小可运行示例

将下方独立示例保存为 `demo_12.py`。在项目根目录用 `uv run python demo_12.py` 运行。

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

## StepBot 动手练习与参考答案

把例子中的 `operation` 改为 `乘以`，观察工具返回的错误。再把配置开关打开，让真实模型听到中文后执行一次，比较两处 `operation` 的值。

**参考答案**

- 中文映射发生在模型侧，StepBot 注册表接收到的是 `multiply`。直接把 `乘以` 写进参数不会匹配运算枚举。
- 工具返回的 `2183` 落在 JSON 的 `result` 字段。会话按调用 ID 把结果交回模型，再由模型组织自然语言回答。

[上一课](../phase-1/11-cancel-turn.md) · [返回学习目录](../README.md) · [下一课](../phase-2/13-tool-activity.md) · 功能提交 `8eeb3ea`
