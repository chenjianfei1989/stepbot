# 第 30 节 保存与读取长期记忆

## 跟做路线

1. **开跑前**　先会开启新会话。真实练习需要模型、MySQL，以及一条便于识别的测试偏好。
2. **读源码时**　从记忆命令跟到保存操作，再观察重启后偏好如何放进系统消息。
3. **学完后**　能指出哪次命令写入了记录，并说明新会话读取偏好和旧轮次恢复的区别。

## 本节讲解内容

- 用 `/remember` 把表达偏好存进 MySQL，再开一个新会话验证它会进入模型请求。
- 区分当前会话的问答历史和跨会话读取的长期偏好。

## 功能是怎么跑起来的

终端识别 `/remember` 后在本地写入 `stepbot_memories`。后续每轮普通问答开始时，StepBot 按 ID 倒序读取最多 20 条偏好，把它们放进系统消息。每条偏好最多 500 个字符，当前用户请求优先。不同会话使用同一数据库时会共用这张表。

## 核心代码位置

| 阅读位置 | 负责的工作 |
| --- | --- |
| [memory_commands.py](../../../stepbot/knowledge/memory_commands.py) | `parse_memory_command()` 识别本地命令并保留偏好文字。 |
| [chat.py](../../../stepbot/conversation/chat.py) | `remember()` 保存偏好，`answer()` 读取本轮偏好。 |
| [prompts.py](../../../stepbot/conversation/prompts.py) | `build_system_message()` 把偏好放进模型上下文。 |
| [memory.py](../../../stepbot/knowledge/memory.py) | `save()` 写入，`recent_preferences()` 读取。 |

## 核心代码逐段讲解

```python
words = command.split(maxsplit=1)
if not words or words[0] not in ("/remember", "/memory"):
    return None
return words[0], words[1].strip() if len(words) == 2 else ""
```

`maxsplit=1` 只在命令与内容之间切一次，因此「我喜欢 用三条要点回答」内部的空格会保留。调用方收到 `None` 时继续检查其他命令，收到二元组时才分派记忆命令。

```python
with self._cursor() as cursor:
    cursor.execute(
        "SELECT content FROM stepbot_memories ORDER BY id DESC LIMIT %s",
        (MAX_CONTEXT_MEMORIES,),
    )
    return [content for (content,) in cursor]
```

数据库返回的每行只有一列。循环解包后，结果变成模型上下文需要的字符串列表。查询使用参数绑定。

## Python 语法专题

- `with` 管理游标上下文，可类比 Java 的 try-with-resources。退出代码块时，上下文管理器负责提交或回滚并关闭游标。
- `(MAX_CONTEXT_MEMORIES,)` 是单元素元组，逗号决定它是元组。`(content,)` 则在循环里把数据库单列结果解包。
- `[content for (content,) in cursor]` 是列表推导式，类似遍历 JDBC 结果并逐条放进 `List<String>`。

## 最小可运行示例

配置模型和 MySQL 后，在 PowerShell 执行 `uv run python main.py`。在 `你：` 后逐行输入：

```text
/remember 第四阶段练习：我喜欢用三条要点概括答案
/new
我在第四阶段练习中保存了什么回答偏好？
```

第一条应显示「已保存长期记忆」，第二条会显示新的会话 ID，第三条进入模型问答。可用 `/memory search 第四阶段练习` 找到演示记录的 ID。

## StepBot 动手练习与参考答案

再退出并重启，问同一个问题。只要它仍在最近 20 条中，新会话就能读取该偏好，因为记录保存在 MySQL。模型的具体措辞可能不同。若要清理测试记录，用第 31 节的删除命令并核对 ID。

[上一课](../phase-3/29-tool-safety.md) · [返回学习目录](../README.md) · [下一课](../phase-4/31-manage-memory.md) · 功能提交 `c7c069e`
