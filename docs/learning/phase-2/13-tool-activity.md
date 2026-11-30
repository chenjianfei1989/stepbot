# 第 13 节 显示工具开关和调用结果

区分工具已启用、工具实际执行、模型最终回答这三个状态。

## 跟做路线

1. **开跑前**　先做第 12 节。真实对话分别用计算器启用和停用的配置重启。
2. **读源码时**　将启动时的工具状态与当轮工具活动分开记录，再去活动格式化逻辑找对应文字。
3. **学完后**　即使最终答案相同，也能根据活动记录判断计算器是否实际执行。

## 本节讲解内容

- 工具开关决定是否把定义放入发给模型的请求。模型可以自己得出同样答案，所以数值一致时要看工具活动。
- `ToolActivity` 把工具名称和结果或错误交给终端。`@dataclass(frozen=True)` 会生成构造与比较等方法，并限制字段重新赋值。字典字段仍可变。
- 普通界面显示工具消息，TUI 在独立状态区显示活动，`--once` 将提示写到 stderr，便于 stdout 用于脚本。

## 功能是怎么跑起来的

终端启动时展示哪些工具已注册。工具实际执行后，`_append_tool_result()` 通过回调发出活动对象。终端或 TUI 收到该对象后展示结果，模型仍会单独收到结构化工具结果并生成最终答复。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | 普通命令行的队列分流和 --once 输出 | [terminal.py](../../../stepbot/cli/terminal.py) |
| 2 | ToolActivity._summary() 和 __str__()，看提示如何生成 | [activity.py](../../../stepbot/tools/activity.py) |
| 3 | `_append_tool_result()`，找出调用回调的时机 | [tool_turn.py](../../../stepbot/conversation/tool_turn.py) |
| 4 | ChatApp._show_tool()，看 TUI 状态 | [tui.py](../../../stepbot/cli/tui.py) |

## 核心代码逐段讲解

### 1. 为工具执行结果选择显示格式

当前源码 [activity.py](../../../stepbot/tools/activity.py)

```python
def _summary(self) -> str:
    if "error" in self.outcome:
        return f"工具 {self.name} 执行失败：{self.outcome['error']}"
    if self.name in (READ_TEXT.name, READ_DOCS.name):
        return f"工具 {self.name} 已读取文本（{len(self.outcome['result'])} 字符）"
    if self.name in (LIST_FILES.name, SEARCH_TEXT.name, SEARCH_DOCS.name):
        return f"工具 {self.name} 已完成，返回 {len(json.loads(self.outcome['result'])['matches'])} 条结果"
    return f"工具 {self.name} 已执行，结果：{self.outcome['result']}"
```

`str(activity)` 会经过 `__str__()`，再由 `_summary()` 选择显示格式。计算器显示实际结果，普通文件读取和文档读取只显示字符数，搜索只显示匹配数，避免把长内容铺满活动区。

### 2. 在单次问答中分开工具提示和答案

当前源码 [terminal.py](../../../stepbot/cli/terminal.py)

```python
reply = conversation.answer(
    question, on_tool=lambda activity: print(f"StepBot：{activity}", file=sys.stderr)
)
```

这里把只做一件事的 `lambda` 交给会话。工具活动经它写到 stderr，正常回复随后由 `print(reply)` 写到 stdout。

## Python 语法专题

### `@dataclass(frozen=True)`

Python 根据字段生成初始化方法、比较方法等，可对照 Java `record` 的用途。`frozen` 阻止重新给字段赋值，字段引用的字典本身仍然可变。

### 回调函数和 `lambda`

回调是在后续某个事件发生时执行的函数，类似 Java 的 `Consumer<ToolActivity>`。Python 的 `lambda` 只写单个表达式，这里调用 `print(...)` 就足够。

## 最小可运行示例

将下方独立示例保存为 `demo_13.py`。在项目根目录用 `uv run python demo_13.py` 运行。

```python
from stepbot.tools import ToolActivity

activity = ToolActivity("calculator", {"result": "2183"})
assert "2183" in str(activity)
failed = ToolActivity("calculator", {"error": "除数不能为零"})
assert "除数不能为零" in str(failed)
```

同一个显示入口能为成功和失败生成可读的提示。

## StepBot 动手练习与参考答案

分别以 `STEPBOT_TOOL_CALCULATOR=false` 和 `true` 重启，问「如果有计算器就调用它，算 37 乘 59」。观察两种模式的最终数值与工具提示。

**参考答案**

- `true` 表示把工具定义交给模型，模型会按需要决定是否调用。看到计算器的执行记录，才说明 Python 计算器实际运行了。
- 两个模式都可能回答 `2183`。单次问答里对比 stderr，普通命令行或 TUI 则看工具活动提示。

[上一课](../phase-2/12-calculator.md) · [返回学习目录](../README.md) · [下一课](../phase-2/14-tool-loop.md) · 功能提交 `ece6677`
