# 第 42 节 通过标准输入输出调用本地 MCP

## 本节讲解内容

- 观察本地子进程提供的工具怎样出现在模型的工具列表里。
- 比较发现阶段、工具审批和结果回传三个环节。

## 功能是怎么跑起来的

启用本地 MCP 后，StepBot 用官方 SDK 启动内置的演示服务，通过标准输入输出完成握手和工具发现。模型能看到 `mcp_local_word_count` 和参数定义。批准调用后再连接本地服务，拿到结果并作为 `tool` 消息交回模型。发现和调用分别打开会话，完成后释放子进程。

## 核心代码位置

| 阅读位置 | 负责的工作 |
| --- | --- |
| [local.py](../../../stepbot/mcp/local.py) | 用 `stdio_client()` 打开进程通信，初始化会话。 |
| [demo_server.py](../../../stepbot/mcp/demo_server.py) | 注册 `word_count()`，按空白统计词数。 |
| [tools.py](../../../stepbot/mcp/tools.py) | 将 MCP 定义和结果转换为 StepBot 工具。 |
| [setup.py](../../../stepbot/tools/setup.py) | 读取权限，发现并注册本地 MCP 工具。 |
| [registry.py](../../../stepbot/tools/registry.py) | 执行时处理审批。 |

## 核心代码逐段讲解

```python
async with stdio_client(parameters, errlog=error_log) as (reader, writer):
    async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=MCP_TIMEOUT_SECONDS)) as session:
        await session.initialize()
        yield session
```

外层管理子进程和通信流，内层管理 MCP 会话。初始化完成后才把会话交给工具发现或调用。退出时上下文按相反顺序关闭。

## Python 语法专题

- `async with` 是支持异步进入和退出的资源管理语法，可类比带异步生命周期的 try-with-resources。
- `await` 等待一个异步操作完成，同时把执行机会交回事件循环，可对照 Java 中的异步任务和调度器。
- `asyncio.run(...)` 从同步代码启动协程并等待完成。StepBot 的工具注册表仍使用同步调用接口。

## 最小可运行示例

在 `.env` 设置 `STEPBOT_TOOL_MCP_LOCAL=ask`，然后运行：

```powershell
uv run --extra mcp python main.py
```

输入「请用本地 MCP 工具统计 `Python Java MCP` 有几个词」。确认提示出来后输入 `y`，工具结果应为 `{"word_count": 3}`。随后模型用这个结果回复。

## StepBot 动手练习与参考答案

再发同样的请求，在审批时输入 `n`。应看到用户拒绝的工具结果。即使模型仍然推断出答案是 3，拒绝提示也能说明这次没有实际执行工具。

无需模型账号也可运行 `uv run --extra mcp python -B -m unittest discover -s tests -p test_local_mcp.py -v`。测试使用真实本地 MCP 子进程和模拟模型。

[返回学习目录](../README.md) · 功能提交 `bf7b744`
