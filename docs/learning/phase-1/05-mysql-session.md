# 第 05 节 在 MySQL 保存与恢复会话

看懂一轮问答如何保存成一条数据库记录，并按顺序恢复模型消息。

## 读懂源码

- `SessionStore` 把会话 ID 放在 `stepbot_sessions`，把一对用户和助手文本放在 `stepbot_turns`。会话 ID 与轮次组成联合主键，可防止覆盖相同轮次。
- SQL 的 `%s` 占位符由 MySQL Connector/Python 绑定参数。它在用法上类似 JDBC 的 `PreparedStatement`，业务值应通过参数传入。
- `@contextmanager`、`yield cursor` 和 `closing()` 组合管理连接及游标的生命周期。可以对照 Java 的 `try-with-resources` 看退出时如何释放资源。

[session.py](../../../stepbot/session.py) · [chat.py](../../../stepbot/chat.py)

## 最小练习

```python
from contextlib import closing
from io import StringIO

with closing(StringIO("第一轮")) as stream:
    assert stream.read() == "第一轮"
assert stream.closed
```

退出 `with` 语句块后，资源被关闭。

## 在 StepBot 中验证

用测试会话完成两轮后退出，运行 `uv run python main.py --resume "实际会话ID"` 再追问。用 MySQL 客户端查看 `SHOW FULL COLUMNS FROM stepbot_turns;`，核对字段的中文注释。

[返回学习目录](../README.md) · 功能提交 `f237c01`
