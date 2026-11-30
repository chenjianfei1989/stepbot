# 第 55 节 用结构化日志定位一次运行

一次问答可能先请求模型，再调用计算器，最后再次请求模型。给这三条记录同一个 `trace_id`，就能从日志里找出完整的调用过程。

## 跟做路线

1. **开跑前**　先会完成一轮普通问答。也可以用本节临时日志观察两层调用。
2. **读源码时**　从一条 `tool_call` 的 `trace_id` 回查同轮模型请求和整轮结果。
3. **学完后**　能用结构化字段关联同一轮事件，并区分一轮失败和某次工具调用失败。

## 本节讲解内容

- 用 `--diagnose` 按会话、追踪、单次操作和后台任务 ID 查询日志。
- 读懂 `id`、`trace_id`、`parent_id`、`session_id` 和 `task_id` 各自的用途。
- 对照 Java 的日志上下文理解 `ContextVar`，以及并行委派时如何传递这份上下文。

## 功能是怎么跑起来的

一轮对话调用 `trace_run()` 生成运行追踪 ID。模型请求和工具执行分别通过 `log_operation()` 写入记录。后台任务也会建立自己的追踪。每条记录有 UTC 时间、操作名称、状态和独立编号，带计时的操作还会记录 `duration_ms`。例如计算器返回结果后，第一、第二次模型请求和计算器调用共享同一个 `trace_id`。

| 字段 | 什么时候用 |
| --- | --- |
| `id` | 精确找到一次操作，例如某次模型请求 |
| `trace_id` | 串起同一轮问答或一次后台执行中的多项操作 |
| `parent_id` | 找到触发子操作的记录，例如专用模型请求的上层委派工具 |
| `session_id` | 查同一聊天会话中的多轮运行 |
| `task_id` | 用 `T` 编号查看任务提交、执行和模型请求，也能看到同一任务的不同执行尝试 |

诊断日志是 `.stepbot-logs/runtime.jsonl`，每行是一条 JSON 记录。它只取运行元数据。正文、工具参数、异常原文、连接地址和密钥留在各自业务路径。`model-requests.jsonl` 是另一份记录原始请求体的学习日志。`--diagnose` 读取的是前者。

## 核心代码位置

| 阅读顺序 | 位置 | 关注点 |
| --- | --- | --- |
| 1 | [chat.py](../../../stepbot/conversation/chat.py) 的 `Conversation.answer()` 和 [worker.py](../../../stepbot/tasks/worker.py) 的 `TaskQueue._run_task()` | 分别用会话 ID 和任务编号建立追踪 |
| 2 | [model.py](../../../stepbot/model.py) 的 `ModelClient.stream_reply()` 和 [registry.py](../../../stepbot/tools/registry.py) 的 `ToolRegistry.run()` | 记录模型请求和工具调用的边界 |
| 3 | [runtime_log.py](../../../stepbot/logs/runtime_log.py) 的 `trace_run()`、`log_operation()` 和 `read_events()` | 关联上下文，生成固定字段，筛选最近记录 |
| 4 | [delegation_batch.py](../../../stepbot/agents/delegation_batch.py) 和 [diagnostics.py](../../../stepbot/cli/diagnostics.py) | 在线程池传递追踪上下文，从 CLI 输出 JSON Lines |

## 核心代码逐段讲解

下面摘出 `log_operation()` 切换当前操作的部分。实际源码还负责计时、标记失败或中断，以及拼装写出的固定字段。

```python
trace = _TRACE.get() or _Trace(uuid4().hex)
identifier = uuid4().hex
token = _TRACE.set(replace(trace, parent_id=identifier))
try:
    yield operation
finally:
    _TRACE.reset(token)
    # 源码接着用进入时的 trace 写出当前操作。
```

进入时把当前操作的 ID 放进上下文，里面再次调用 `log_operation()` 就能拿到父 ID。退出时用 `token` 恢复之前的上下文。父操作往往在子操作完成后才写入，所以文件里可能先读到子记录，再读到父记录。可以沿 `parent_id` 关联，行号只表示写入顺序。

## Python 语法专题

- `ContextVar` 可类比 Java 日志 MDC 保存的上下文。`set()` 返回恢复旧值所需的令牌，配合 `finally` 将上下文限制在当前操作内。
- `replace(trace, parent_id=identifier)` 从冻结的数据类复制一个对象并覆盖指定字段，其余字段由原对象提供。
- 线程池里的 `copy_context().run(...)` 显式让子任务在复制的上下文中执行。普通的 Python 线程池提交调用本身不会完成这一步。
- `deque(maxlen=30)` 是有界双端队列。扫描文件时每追加一条匹配记录，超过 30 条会自动移除最早的一条。它类似手动给 Java 的 `ArrayDeque` 加容量上限。

## 最小可运行示例

保存为项目根目录的 `demo_55.py`，运行 `uv run python demo_55.py`。示例把运行日志写到临时目录，仅用两层调用演示关联字段。

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from stepbot.logs.runtime_log import log_operation, read_events, trace_run

with TemporaryDirectory() as directory:
    path = Path(directory) / "runtime.jsonl"
    with patch("stepbot.logs.runtime_log.RUNTIME_LOG", path):
        with trace_run(task_id=55), log_operation("task_run"):
            with log_operation("model_request"):
                pass
        request, task = read_events("T55")
        assert request["parent_id"] == task["id"]
        assert request["trace_id"] == task["trace_id"]
        print(request["event"], "->", task["event"])
```

预期输出 `model_request -> task_run`。

## StepBot 动手练习与参考答案

1. 启用计算器，在普通终端问「请用计算器算 123.45 × 6」。若需要确认，确认后记下会话 ID。另开 PowerShell 运行 `uv run python main.py --diagnose`，也可把会话 ID 接在 `--diagnose` 后。
2. 找到一条 `tool_call` 的 `trace_id`，再用它查询。若模型发起一次计算器调用，结果通常包含「模型请求 → 计算器 → 模型请求」。检查 `tool` 是 `calculator`，以及 `status` 是否为 `completed`。
3. 再提交一条后台问答，等结束后用 `uv run python main.py --diagnose T1` 查看实际编号。预期能把 `task_submitted`、`model_request` 和 `task_run` 对上。运行 `uv run python -m unittest discover -s tests -p test_runtime_log.py` 可用测试替身复现关联和正文排除验证。

[上一课](../phase-6/54-rabbitmq-dispatch.md) · [返回学习目录](../README.md) · [下一课](../phase-7/56-local-worker-lifecycle.md) · 功能提交 `d060de3`
