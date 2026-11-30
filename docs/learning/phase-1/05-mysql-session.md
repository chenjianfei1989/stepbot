# 第 05 节 在 MySQL 保存与恢复会话

看懂一轮问答如何保存成一条数据库记录，并按顺序恢复模型消息。

## 跟做路线

1. **开跑前**　先会从终端记下会话 ID。完整练习要使用可读写的测试 MySQL 和模型配置。
2. **读源码时**　用同一个会话 ID 对照 `SessionStore.append_turn()` 写入的行和 `SessionStore.load()` 返回的消息。
3. **学完后**　能解释为什么一行问答恢复成两条消息，以及两轮的顺序由什么决定。

## 本节讲解内容

- `SessionStore` 把会话 ID 放在 `stepbot_sessions`，把一对用户和助手文本放在 `stepbot_turns`。会话 ID 与轮次组成联合主键，可防止覆盖相同轮次。
- SQL 的 `%s` 占位符由 MySQL Connector/Python 绑定参数。它在用法上类似 JDBC 的 `PreparedStatement`，业务值应通过参数传入。
- `@contextmanager`、`yield cursor` 和 `closing()` 组合管理连接及游标的生命周期。可以对照 Java 的 `try-with-resources` 看退出时如何释放资源。

## 功能是怎么跑起来的

会话有独立 ID，一轮完成后，用户文本和助手回复作为一条记录写入 `stepbot_turns`。恢复时先确认 ID 存在，再按轮次排序读回记录。每行依次还原为 `user` 和 `assistant` 两条模型消息。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | SessionStore.cursor()，看连接和游标寿命 | [session.py](../../../stepbot/session.py) |
| 2 | `SessionStore.load()` 和 `append_turn()`，看行与消息之间的转换 | [session.py](../../../stepbot/session.py) |
| 3 | `Conversation._save_turn()`，看调用方什么时候写入并更新内存 | [chat.py](../../../stepbot/conversation/chat.py) |

## 核心代码逐段讲解

### 1. 把游标交给 with 里的调用方

当前源码 [session.py](../../../stepbot/session.py)

```python
# 缓冲查询结果，便于在同一个游标上先检查会话，再读取历史。
with closing(connection), closing(connection.cursor(buffered=True)) as cursor:
    yield cursor
```

调用 `cursor()` 的代码进入 `with` 时拿到游标。两个 `closing()` 会在退出时按相反顺序关闭游标和连接。发生异常时，同样会走资源清理。

### 2. 以一条 INSERT 保存一轮

当前源码 [session.py](../../../stepbot/session.py)

```python
def append_turn(
    self, session_id: str, turn_number: int, user_text: str, assistant_text: str
) -> None:
    """一次保存一轮问答，避免并发写入覆盖已有记录。"""
    with self.cursor() as cursor:
        try:
            cursor.execute(
                """
                INSERT INTO stepbot_turns (session_id, turn_number, user_text, assistant_text)
                VALUES (%s, %s, %s, %s)
                """,
                (session_id, turn_number, user_text, assistant_text),
            )
        except mysql.connector.IntegrityError as error:
            if error.errno == ER_DUP_ENTRY:
                # 两个进程恢复同一会话后，可能同时尝试插入相同的轮次。
                raise SessionError("该会话已在另一个进程中更新，请退出后重新恢复会话。") from None
            raise
```

SQL 参数与语句分开传给驱动。`(session_id, turn_number)` 是联合主键，当两个进程尝试写同一轮时，后到的插入会收到重复主键错误。

## Python 语法专题

### `@contextmanager` 里的 `yield`

装饰器将生成器包装成上下文管理器。`yield` 前准备资源，`yield` 的值交给 `with ... as ...`，离开后生成器继续收尾。可以用 Java 的 `try-with-resources` 对照资源生命周期。

### SQL 参数绑定

`cursor.execute(sql, params)` 让数据库驱动按参数处理业务值，类似 JDBC `PreparedStatement`。Python 用元组组织这组参数，`(session_id,)` 的尾逗号表示只有一个元素的元组。

## 最小可运行示例

将下方独立示例保存为 `demo_05.py`。在项目根目录用 `uv run python demo_05.py` 运行。

```python
from contextlib import closing
from io import StringIO

with closing(StringIO("第一轮")) as stream:
    assert stream.read() == "第一轮"
assert stream.closed
```

退出 `with` 语句块后，资源被关闭。

## StepBot 动手练习与参考答案

用测试会话完成两轮后退出，运行 `uv run python main.py --resume "实际会话ID"` 再追问。用 MySQL 客户端查看 `SHOW FULL COLUMNS FROM stepbot_turns;`，核对字段的中文注释。

**参考答案**

- 恢复后，`load()` 按轮次拼回角色列表。第 1 轮的用户消息与助手消息排在第 2 轮之前。
- 查询 `SHOW FULL COLUMNS FROM stepbot_turns` 可以看到中文列注释。表里一行对应一次完整问答，模型历史则每轮有两条消息。

[上一课](../phase-1/04-new-session.md) · [返回学习目录](../README.md) · [下一课](../phase-1/06-streaming.md) · 功能提交 `f237c01`
