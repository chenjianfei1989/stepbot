# 第 28 节 用 JSON 脚本组合已授权工具

把两次调用放进同一个脚本，让第二步直接使用第一步的结果，并只返回指定的输出。

## 跟做路线

1. **开跑前**　先做第 12 和 23 节。用本节计算器脚本观察本地注册表。
2. **读源码时**　给两次工具调用分别标出输入，其中一次从前一步取结果，再跟踪预算和审批。
3. **学完后**　能解释引用怎样解析，且能指出额度用尽或审批拒绝时流程停在哪里。

## 本节讲解内容

- 用 `steps`、`{"from": "步骤 ID"}`、`outputs` 描述顺序、依赖和返回结果。
- 脚本里可调用的工具如何与当前注册表求交集，子调用如何继续走审批。
- 普通调用与脚本子步骤如何共用一轮 5 次的额度。

## 功能是怎么跑起来的

启用 `STEPBOT_TOOL_SCRIPT` 后，模型可以提交一个 JSON 脚本。程序先检查步骤 ID、工具名称、向前引用和输出列表，再预留额度。通过后按顺序执行，每步产出的文本按 ID 存在临时字典里。最终结果只包含 `outputs` 选中的步骤。

目前可组合计算器、当前时间、文件属性、文本读取和 Python 环境查询。每个子步骤由 `ToolRegistry.run()` 执行，对应工具需要审批时仍会单独确认。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | `_script_tool()` 生成参数说明，`_run_script()` 把子调用交给注册表 | [registry.py](../../../stepbot/tools/registry.py) |
| 2 | `run_tool_script()` 校验、解析引用并组装输出 | [tool_script.py](../../../stepbot/tool_script.py) |
| 3 | `generate_reply()` 中的 `reserve_calls()` | [tool_turn.py](../../../stepbot/conversation/tool_turn.py) |
| 4 | 权限、额度、输出和无效引用的验证 | [test_tool_script.py](../../../tests/test_tool_script.py) |

## 核心代码逐段讲解

### 1. 用前一步的结果替换引用

```python
resolved = {
    name: results[value["from"]] if isinstance(value, dict) else value
    for name, value in parameters.items()
}
outcome = run_step(tool_name, resolved)
```

这里的 `parameters` 已通过前置检查，字典值只能是形如 `{"from": "product"}` 的引用，且 ID 已在前面出现。例如第二步的 `left` 引用第一步 `product`，就从临时结果字典取出 `"144"`。像 `"5"` 这样的直接参数原样传给计算器。若某一步返回错误，脚本立即停止。

### 2. 调用次数由同一个闭包管理

```python
def reserve_calls(count: int) -> bool:
    nonlocal tool_count
    if tool_count + count > MAX_TOOL_CALLS:
        return False
    tool_count += count
    return True
```

脚本入口占用一次，两个子步骤再占两次，总共占用三次。本轮还可进行两次普通调用。最多能声明四个子步骤，因为入口本身也占一格。脚本执行任何一步前先预留整组额度，所以预算不足时可以在零子步骤执行的状态下返回错误。

## Python 语法专题

- `self._tools.keys() & SCRIPTABLE_TOOLS` 求两个名称集合的交集，可以类比 Java 的 `Set.retainAll()`。`&` 这里只返回一个新集合。
- `x if condition else y` 是 Python 条件表达式，作用类似 Java 的 `condition ? x : y`。在字典推导式里，它决定每个参数的值。
- `nonlocal tool_count` 指向外层 `generate_reply()` 中的局部变量。这样内层函数可以修改外层绑定。Java Lambda 捕获的局部变量要求有效 final，若要修改可使用独立状态对象。
- `parameters.items()` 每次给出一个键值对。`for name, value in ...` 直接把键与值解包到两个变量。

## 最小可运行示例

在项目根目录保存为 `demo_28.py`，运行 `uv run python demo_28.py`。示例从实际注册表调用脚本，也能观察输入和返回的两层 JSON。

```python
import json

from stepbot.tools import CALCULATOR, RUN_SCRIPT_NAME, ToolRegistry

script = {
    "steps": [
        {"id": "product", "tool": "calculator",
         "arguments": {"operation": "multiply", "left": "16", "right": "9"}},
        {"id": "total", "tool": "calculator",
         "arguments": {"operation": "add", "left": {"from": "product"}, "right": "5"}},
    ],
    "outputs": ["total"],
}
call = {
    "id": "script-demo",
    "type": "function",
    "function": {"name": RUN_SCRIPT_NAME, "arguments": json.dumps(script)},
}
outcome = ToolRegistry(CALCULATOR, script_permission="allow").run(call)
selected = json.loads(outcome["result"])
assert selected == {"outputs": {"total": "149"}}
print(selected)
```

## StepBot 动手练习与参考答案

### 在聊天里观察三次确认

1. 在项目 `.env` 中将脚本和计算器都设为 `ask`。

   ```dotenv
   STEPBOT_TOOL_SCRIPT=ask
   STEPBOT_TOOL_CALCULATOR=ask
   ```

2. 如果当前看到的是 `你：`，先输入 `/exit` 回到 PowerShell，再在项目目录运行 `python main.py`。
3. 在 `你：` 后一次发完下面的请求。

   > 请用 `run_tool_script` 执行两步计算。第一步 `product` 用计算器算 16 乘以 9，第二步 `total` 用第一步的结果加 5。只返回 `total`。

4. 对照预览依次输入三次 `y`。

   | 次数 | 确认内容 | 观察点 |
   | --- | --- | --- |
   | 1 | 整个脚本 | 第二步的 `left` 是 `{"from": "product"}`。 |
   | 2 | 执行第一步计算 | 计算器收到 `16 × 9`。 |
   | 3 | 执行第二步计算 | 计算器收到 `144 + 5`，引用已替换为第一步的结果。 |

**参考答案**

- 第三次预览的左操作数是 `144`。最终查看终端的 `run_tool_script` 工具活动，应显示以下结果，其中只包含 `outputs` 选中的步骤。

  ```json
  {"outputs": {"total": "149"}}
  ```

- 再发起一次同样的请求。批准整个脚本后，在第一次计算的预览处直接按回车，工具会报告 `product` 步骤被拒绝，第二步不会执行。

### 用代码复现无效引用

把本节示例中第二步的引用改成 `{"from": "total"}` 再运行。先打印 `outcome`，也就是调用注册表返回的字典，再看其中的错误原因。第二步引用自己的 ID 会在校验阶段报错，第一步也不会开始执行。

如果模型没有按要求调用脚本，可以在 PowerShell 运行 `uv run python -B -m unittest discover -s tests -p test_tool_script.py -v`，固定验证结果传递、审批和无效引用。

[上一课](../phase-3/27-python-tool.md) · [返回学习目录](../README.md) · [下一课](../phase-3/29-tool-safety.md) · 功能提交 `3e80eb5`
