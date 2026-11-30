# 第 25 节 受限的本地进程执行环境

把 `execution.run_process()` 当成工程中的一层 `ProcessBuilder` 封装，读懂启动、收集结果和清理进程三个环节。

## 跟做路线

1. **开跑前**　只启动本节的本地测试进程。Windows 进程组清理由对应平台测试覆盖。
2. **读源码时**　用 `run_process()` 对比正常结束和错误工作目录，记录退出状态与输出。
3. **学完后**　能指出目录在哪一步检查，并区分程序退出与等待超时。

## 本节讲解内容

- 如何将工作目录限定在工作区内，并为子进程构造最小环境。
- 为什么标准输出和标准错误合并后要边读边限制字节数。
- 超时、取消和正常退出时，执行器如何回收派生进程。

## 功能是怎么跑起来的

调用方传入程序的绝对路径和分开的参数。执行器解析工作目录，以新环境启动子进程，并开启读线程处理输出。调用线程检查取消信号、运行时间和输出上限，最后返回退出码及结果标记。Windows 上，辅助进程先等到加入 Job Object 再启动目标程序，以便统一回收目标及其派生进程。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | `ExecutionResult` 和 `_working_directory()` | [execution.py](../../../stepbot/processes/execution.py) |
| 2 | `run_process()`、`_read_output()` 和 `_stop_process()` | [execution.py](../../../stepbot/processes/execution.py) |
| 3 | Windows Job Object 的增加进程与关闭行为 | [_windows_job.py](../../../stepbot/processes/_windows_job.py) |
| 4 | 目录、环境、超时、取消和派生进程测试 | [test_execution.py](../../../tests/test_execution.py) |

## 核心代码逐段讲解

### 1. 先找到实际目录

```python
root = workspace.resolve(strict=True)
directory = (root / cwd).resolve(strict=True)
if directory.is_relative_to(root) and directory.is_dir():
    return directory
```

`resolve(strict=True)` 查找实际路径，路径不存在时会报错。两边都解析后，才用 `is_relative_to()` 判断是否仍在工作区内。目录检查限制的是进程从哪里启动。进程对文件和网络的访问仍由当前系统账户的权限决定。

### 2. 按块读取并保留有限输出

```python
remaining = limit - len(output)
output.extend(chunk[:remaining])
if len(chunk) > remaining:
    overflow.set()
    stopped.wait()
    return
```

`chunk` 是本次从管道读取的字节，`output` 是累积用的 `bytearray`。当一块数据超过剩余额度时，只保存能装下的部分，并通知执行线程终止进程。默认上限为 64 KiB。执行线程平时也会检查用 `monotonic()` 算出的 30 秒默认时限。

## Python 语法专题

- `root / cwd` 使用 `Path` 的运算符重载拼路径，作用类似 Java 的 `root.resolve(cwd)`。Python 对整条路径做实际解析时另用 `Path.resolve()`。
- `chunk[:remaining]` 从首字节取到 `remaining` 之前，类似 Java 数组的 `Arrays.copyOfRange(chunk, 0, remaining)`。Python 切片会自动将超出长度的结束位置截在末尾。
- `@dataclass(frozen=True)` 自动生成构造方法等，并限制实例字段赋值。可以把 `ExecutionResult` 当成承载执行结果的 Java record 来读。
- `Popen(..., env=environment)` 使用指定映射创建子进程环境。这个映射与父进程的 `os.environ` 是两份数据。

## 最小可运行示例

在项目根目录保存为 `demo_25.py`，运行 `uv run python demo_25.py`。示例只启动一个本地 Python 进程，运行目录为临时子目录。

```python
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from stepbot.processes.execution import run_process

with TemporaryDirectory() as folder:
    workspace = Path(folder)
    (workspace / "sandbox").mkdir()
    result = run_process(
        [sys.executable, "-c", "from pathlib import Path; print(Path.cwd().name)"],
        workspace=workspace,
        cwd=Path("sandbox"),
    )
    assert result.returncode == 0
    assert result.output.decode().strip() == "sandbox"
    assert not result.timed_out
print("子进程从指定工作目录启动")
```

## StepBot 动手练习与参考答案

运行 `uv run python -B -m unittest discover -s tests -p test_execution.py -v`。然后修改临时示例中的 `cwd` 为 `Path("..")`，看它在启动前如何失败。

**参考答案**

- 子目录存在时，进程的当前目录是 `sandbox`。把工作目录指向临时工作区外时，`_working_directory()` 会报 `ExecutionError`。
- 测试中的标准输出、标准错误和退出码能分别说明程序做了什么、执行是否成功。超时和输出截断有各自标记，即使退出码非零也能进一步判断原因。

[上一课](../phase-3/24-credential-vault.md) · [返回学习目录](../README.md) · [下一课](../phase-3/26-shell-tool.md) · 功能提交 `47e7422`
