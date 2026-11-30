# 第 27 节 查看 Python 环境并审批执行代码

看懂如何执行一段已确认的 Python 代码，并在终端找到代码生成的文件。

## 跟做路线

1. **开跑前**　先做第 25 节。使用本节临时目录及无外部依赖的 Python 示例。
2. **读源码时**　先检查解释器信息，再对比批准与拒绝时的进程输出和新生成文件列表。
3. **学完后**　能解释哪个解释器执行了代码，并用测试文件核对执行结果。

## 本节讲解内容

- `python_info` 与 `run_python` 的用途，以及它们如何共享一个工具开关。
- 如何在审批前计算输出目录，批准后才创建目录并执行完整代码。
- 字节上限、`Path.mkdir()`、`uuid4()` 和 Python 启动参数在工程中的作用。

## 功能是怎么跑起来的

`STEPBOT_TOOL_PYTHON` 控制两个工具。查询环境时，`python_info` 返回版本、平台和默认限制。执行代码时，`run_python` 先检查代码，再展示完整预览和输出目录。批准后，代码使用公共执行器在工作区 `.stepbot-runs/` 下面的独立目录运行。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | `PYTHON_INFO`、`RUN_PYTHON` 和注册分组 | [execution_tools.py](../../../stepbot/tools/execution_tools.py) · [registry.py](../../../stepbot/tools/registry.py) |
| 2 | `_python_info()`、`_run_python()`、`_python_output_entries()` | [execution_tools.py](../../../stepbot/tools/execution_tools.py) |
| 3 | 共用进程执行的 `run_process()` | [execution.py](../../../stepbot/processes/execution.py) |
| 4 | 拒绝、独立目录和部分输出的验证 | [test_python_tool.py](../../../tests/test_python_tool.py) |

## 核心代码逐段讲解

### 1. 计算目录并验证预览能准确显示

```python
code = code.replace("\r\n", "\n")
if any(ch not in "\n\t" and not ch.isprintable() for ch in code):
    raise ToolError("代码包含无法在确认预览中显示的字符。")
if len(code.encode("utf-8")) > MAX_PYTHON_CODE_BYTES:
    raise ToolError(f"Python 代码最多支持 {MAX_PYTHON_CODE_BYTES // 1024} KiB。")
```

代码先把 Windows 风格换行转成统一换行。预览可保留普通字符、换行和制表符，含其他不可打印字符的代码会停止。随后检查 UTF-8 字节数是否超过 8 KiB。函数用 UUID 拼出新的输出目录路径，先预览，批准并通过路径复查后才调用 `mkdir()`。

### 2. 批准后执行并附上目录

```python
result = _execute_python(["-I", "-u", "-c", code], directory, context)
return f"{result}\n输出目录：{directory.as_posix()}\n目录内容：\n{_python_output_entries(directory)}"
```

`-c` 后面的一个参数就是完整代码。`-u` 关闭标准输出和标准错误的缓冲，便于及时看到输出。`-I` 让解释器忽略外部 Python 配置和用户级包，并排除当前目录对模块查找的影响。脚本的当前工作目录仍是所预览的目录，`Path("hello.txt")` 可以在那里写文件。进程以当前账户权限运行。

## Python 语法专题

- `any(... for ch in code)` 一遇到满足条件的字符就返回 `True`，类似 Java Stream 的 `anyMatch()`。
- `len(code)` 数的是 Python 字符串长度，`len(code.encode("utf-8"))` 数字节。比如 `"你好"` 有两个字符，UTF-8 编码占六字节。
- `uuid4().hex` 返回随机 UUID 的十六进制字符串。可以用 Java 的 `UUID.randomUUID()` 类比。每次调用用新路径，两个脚本可以都生成同名的 `hello.txt`。
- `directory.parent.mkdir(exist_ok=True)` 允许父目录已存在，`directory.mkdir()` 则要求新运行目录可创建，避免复用已有输出目录。
- 示例里的 `(output_file,) = ...` 是单元素解包。用于断言这次查询恰好找到一个生成文件，结果为空或多于一个都会报错。

## 最小可运行示例

在项目根目录保存为 `demo_27.py`，运行 `uv run python demo_27.py`。回调模拟批准，文件生成在临时工作区。

```python
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from stepbot.tools import PYTHON_RUNS_DIR, RUN_PYTHON, ToolRegistry

code = (
    "from pathlib import Path\n"
    "Path('hello.txt').write_text('Hello, StepBot!', encoding='utf-8')\n"
    "print('hello.txt')"
)
call = {
    "id": "python-demo",
    "type": "function",
    "function": {"name": RUN_PYTHON.name, "arguments": json.dumps({"code": code})},
}
with TemporaryDirectory() as folder:
    workspace = Path(folder).resolve()
    with patch("stepbot.tools.workspace.WORKSPACE_ROOT", workspace):
        outcome = ToolRegistry(RUN_PYTHON).run(call, approve_tool=lambda proposal: True)
    assert "退出码：0" in outcome["result"]
    (output_file,) = (workspace / PYTHON_RUNS_DIR).glob("*/hello.txt")
    assert output_file.read_text(encoding="utf-8") == "Hello, StepBot!"
print("脚本输出和生成文件已验证")
```

## StepBot 动手练习与参考答案

### 在聊天里执行代码并找到生成文件

1. 确认项目 `.env` 中有 `STEPBOT_TOOL_PYTHON=ask`。如果刚修改配置，先在 `你：` 后输入 `/exit`，回到 PowerShell，再运行 `python main.py`。
2. 在 `你：` 后发出下面的请求。

   > 请用 `run_python` 创建 `hello.txt`，写入 `Hello, StepBot!`，并用 `print()` 打印文件名。

3. 查看终端展示的完整代码和输出目录。确认代码只创建这次演示要用的文件后，输入 `y` 执行。
4. 在终端的工具结果中，对照退出码、命令输出和目录内容。下面是临时工作区中的一次实际运行结果，目录编号每次都会变。

   ```text
   退出码：0
   命令输出：
   hello.txt

   输出目录：…/.stepbot-runs/python-86ae3ce4573b40b487eae7a39419d2ae
   目录内容：
   'hello.txt'
   ```

5. 复制终端显示的完整输出目录，在 IDEA 或文件资源管理器里打开 `hello.txt`。文件内容应为 `Hello, StepBot!`。

**参考答案**

- `print()` 让文件名出现在「命令输出」，`write_text()` 才把正文写入文件。「目录内容」列出的 `hello.txt` 是脚本运行后实际留在该目录中的文件。
- 再批准一次同样的请求，会生成新的运行目录。两次创建的 `hello.txt` 可以同时打开。
- 再发一次请求，看到 `[y/N]` 时直接按回车拒绝。终端会报告拒绝，预览中显示的本次运行目录不会创建。

### 查看 Python 环境

在 `你：` 后问「请用 `python_info` 查看 Python 运行环境」。如果工具组设置为 `ask`，查询也会弹出一次普通审批。批准后会看到 Python 版本、平台、代码及输出上限、超时时间和输出根目录名称。

[上一课](../phase-3/26-shell-tool.md) · [返回学习目录](../README.md) · [下一课](../phase-3/28-tool-script.md) · 功能提交 `efbd12f`
