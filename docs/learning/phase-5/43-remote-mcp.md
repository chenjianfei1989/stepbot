# 第 43 节 连接远程 MCP 服务并验证凭据传递

## 跟做路线

1. **开跑前**　先做第 42 节。用本地测试替身，不需要远程账号或真实令牌。
2. **读源码时**　跟踪工具发现、结果转换和 307 重定向时的失败处理。
3. **学完后**　能从测试断言指出请求只发往原地址，并解释发现失败怎样反馈给启动流程。

## 本节讲解内容

- 配置 HTTPS Streamable HTTP 入口和可选的 Bearer 令牌。
- 用测试服务观察工具发现、调用和连接失败的提示。

## 功能是怎么跑起来的

StepBot 根据显式配置连接远程服务，完成初始化并发现工具，然后给名称加上 `mcp_remote_` 前缀。执行时复用本地 MCP 的工具转换和审批流程。远程 HTTP 客户端单独组装认证头，模型请求携带的是工具定义、调用参数和返回结果。

## 核心代码位置

| 阅读位置 | 负责的工作 |
| --- | --- |
| [remote.py](../../../stepbot/mcp/remote.py) | 校验 HTTPS 端点，设置凭据和重定向处理。 |
| [tools.py](../../../stepbot/mcp/tools.py) | 列出各页工具，调用并转换结果。 |
| [setup.py](../../../stepbot/tools/setup.py) | 把发现的远程工具加入通用注册表。 |
| [registry.py](../../../stepbot/tools/registry.py) | 执行时处理审批。 |
| [test_remote_mcp.py](../../../tests/test_remote_mcp.py) | 测试凭据边界、拒绝重定向和连接异常。 |

## 核心代码逐段讲解

```python
headers = {"Authorization": f"Bearer {token}"} if token else {}
async with AsyncClient(
    headers=headers, timeout=MCP_TIMEOUT_SECONDS, follow_redirects=False, trust_env=False,
    event_hooks={"response": [_reject_redirect]},
) as client:
    # 这个客户端由远程 MCP 会话使用。
    ...
```

有令牌才添加认证头。响应钩子还会拦下重定向，要求配置服务的最终地址。连接失败会转换为终端可读的提示。可以通过测试检查令牌未进入模型请求。

## Python 语法专题

- `x if condition else y` 类似 Java 的三元表达式。这里根据令牌是否为空构造不同的字典。
- f-string 中的 `{token}` 用来拼接认证头。它只在构造远程 HTTP 客户端时使用。
- `partial(_session, endpoint, token)` 预先绑定两个参数，得到无参数的会话工厂，类似 Java Lambda 捕获配置后返回连接。

## 最小可运行示例

无需远程账号，在 PowerShell 运行：

```powershell
uv run --extra mcp python -B -m unittest discover -s tests -p test_remote_mcp.py -v
```

预期 3 项测试通过。HTTP 测试服务检查令牌，返回 `{"word_count": 3}`，随后测试确认工具结果进入模型对话。如果有自己的服务，在 `.env` 填入 `STEPBOT_TOOL_MCP_REMOTE=ask`、`STEPBOT_MCP_REMOTE_URL` 和服务需要的 `STEPBOT_MCP_REMOTE_TOKEN`，再用 `uv run --extra mcp python main.py` 启动。

## StepBot 动手练习与参考答案

阅读测试中的 307 重定向场景。客户端只访问原始地址，启动阶段返回「无法发现远程 MCP 工具」。令牌不会随重定向发送。当前配置接受静态 Bearer 令牌，适用服务见工具帮助。[远程 MCP 用法](../../help.md#连接远程-mcp-服务)

[上一课](../phase-5/42-local-mcp.md) · [返回学习目录](../README.md) · [下一课](../phase-5/44-python-extensions.md) · 功能提交 `e3ddaba`
