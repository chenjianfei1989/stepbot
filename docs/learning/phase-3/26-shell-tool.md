# 第 26 节 审批后运行 Shell 测试命令

把上一节的执行器接到终端对话，观察模型请求、预览、进程和测试结果如何串起来。

## 跟做路线

1. **开跑前**　先做第 23 和 25 节。在本节临时项目中运行固定的标准库测试。
2. **读源码时**　跟踪白名单选项如何变成启动参数，以及拒绝时在审批的哪一步返回。
3. **学完后**　能从测试输出核实只运行了选定命令，拒绝路径无测试进程输出。

## 本节讲解内容

- `run_shell` 如何把支持的测试命令映射为 Python 参数列表。
- 为什么模型调用需要先验证命令和目录，再展示预览，并在批准后复查目录。
- 退出码、超时和截断标记如何变成用户能读懂的结果。

## 功能是怎么跑起来的

`STEPBOT_TOOL_SHELL` 启用后，模型可以选择 `run_shell`。当前支持 `python -m unittest discover -s tests` 和 `python -m pytest`，后者需要在当前环境安装 pytest。工具只会运行这两个已列出的测试命令，使用启动 StepBot 的 Python 解释器。工具通过审批回调取得用户决定，再调用公共执行器。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | `TEST_COMMANDS` 和 `RUN_SHELL` | [execution_tools.py](../../../stepbot/tools/execution_tools.py) |
| 2 | `_run_shell()` 预览和复查目录，`_execute_python()` 整理结果 | [execution_tools.py](../../../stepbot/tools/execution_tools.py) |
| 3 | `run_process()` 与 `generate_reply()` 传入的取消回调 | [execution.py](../../../stepbot/processes/execution.py) · [tool_turn.py](../../../stepbot/conversation/tool_turn.py) |
| 4 | 审批、无效参数和真实测试进程的验证 | [test_shell_tool.py](../../../tests/test_shell_tool.py) |

## 核心代码逐段讲解

### 1. 把已知命令转换为参数

```python
TEST_COMMANDS = {
    "python -m unittest discover -s tests": ("unittest", "discover", "-s", "tests"),
    "python -m pytest": ("pytest",),
}
```

工具先检查 `command` 是字符串，再用这个字典判断是否允许。要求目录是 StepBot 启动目录内的子目录，缺省为 `.`。审批通过后再次解析请求目录，避免目录在等待用户按键期间重定向。源码最后用 `_execute_python(["-m", *TEST_COMMANDS[command]], directory, context)` 传入分开的 Python 参数。

### 2. 把退出码和异常状态交给终端

```python
lines = [f"退出码：{result.returncode}"]
if result.timed_out:
    lines.append(f"运行超过 {DEFAULT_TIMEOUT_SECONDS:g} 秒，进程已终止。")
if result.output_truncated:
    lines.append(f"输出超过 {DEFAULT_OUTPUT_BYTES // 1024} KiB，保留前 {DEFAULT_OUTPUT_BYTES // 1024} KiB。")
```

测试程序返回非零退出码时，这仍是一次已经完成的进程调用。退出码和输出会一起返回，具体原因可以从测试失败信息、模块缺失信息或超时提示判断。工具启动失败或用户拒绝时，返回的是工具错误。

## Python 语法专题

- 单元素元组 `("pytest",)` 的逗号很重要。`("pytest")` 只是给字符串加括号。
- `["-m", *TEST_COMMANDS[command]]` 将元组元素展开到列表。Java 可用 `addAll` 将参数追加到命令列表，最终同样保留每项参数的边界。
- `arguments.keys() - {"command", "directory"}` 得到传入键中不支持的部分。读作“实参名减去允许的实参名”。
- 格式说明 `:g` 可把 `30.0` 显示为 `30`。`// 1024` 在这里用整数除法把字节数换成 KiB。

## 最小可运行示例

在项目根目录保存为 `demo_26.py`，运行 `uv run python demo_26.py`。例子用临时项目和自动审批回调执行一条标准库测试。

```python
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from stepbot.tools import RUN_SHELL, ToolRegistry

with TemporaryDirectory() as folder:
    workspace = Path(folder).resolve()
    tests = workspace / "tests"
    tests.mkdir()
    (tests / "test_demo.py").write_text(
        "import unittest\n"
        "class Demo(unittest.TestCase):\n"
        "    def test_two_plus_two(self):\n"
        "        self.assertEqual(2 + 2, 4)\n",
        encoding="utf-8",
    )
    call = {
        "id": "shell-demo",
        "type": "function",
        "function": {
            "name": RUN_SHELL.name,
            "arguments": json.dumps({"command": "python -m unittest discover -s tests"}),
        },
    }
    with patch("stepbot.tools.workspace.WORKSPACE_ROOT", workspace):
        outcome = ToolRegistry(RUN_SHELL).run(call, approve_tool=lambda proposal: True)
    assert "退出码：0" in outcome["result"]
    assert "Ran 1 test" in outcome["result"]
    print(outcome["result"])
```

## StepBot 动手练习与参考答案

### 在聊天里运行项目测试

1. 在项目 `.env` 设置 `STEPBOT_TOOL_SHELL=ask`。如果当前看到的是 `你：`，先输入 `/exit` 回到 PowerShell，再从项目目录运行 `python main.py`。
2. 在 `你：` 后发送下面的请求。

   > 请用 `run_shell` 运行 `python -m unittest discover -s tests`，然后告诉我退出码和通过了多少项测试。

3. 在审批预览中检查工作目录是项目目录，命令是 `python -m unittest discover -s tests`，解释器是启动 StepBot 的 Python。确认后，在 `[y/N]` 处输入 `y`。

**参考答案**

- 批准后，查看终端的 `run_shell` 工具活动。下面是用项目现有测试实跑的一次输出。测试数量和耗时会随项目和机器变化。

  ```text
  退出码：0
  命令输出：
  .......................
  ----------------------------------------------------------------------
  Ran 23 tests in 8.196s

  OK
  ```

- `unittest` 默认每通过一项测试显示一个点。`Ran 23 tests` 是运行数量，`OK` 表示这一轮全部通过。遇到失败时，从实际输出查失败项和原因。
- 再发送一次相同请求，这次在 `[y/N]` 处直接按回车。终端应报告拒绝，测试进程不会启动。

[上一课](../phase-3/25-process-execution.md) · [返回学习目录](../README.md) · [下一课](../phase-3/27-python-tool.md) · 功能提交 `4a29185`
