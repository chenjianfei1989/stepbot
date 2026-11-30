# 第 31 节 查看、搜索、更新和删除长期记忆

## 跟做路线

1. **开跑前**　先做第 30 节，记下测试偏好的 ID，只修改这条记录。
2. **读源码时**　对同一 ID 执行搜索、更新与删除，在 `manage_memories()` 找相应存储调用。
3. **学完后**　能按 ID 确认更新后的值及删除后的查询结果，并解释旧聊天仍可能提到原文。

## 本节讲解内容

- 用列表和搜索找到记录 ID，再更新或删除指定记录。
- 理解分页为何多查一条，以及如何处理「更新为原文」的情况。

## 功能是怎么跑起来的

`/memory` 由 `Conversation.local_data_command()` 识别，终端负责安排本地执行。命令模块把参数转成页码、关键词或 ID，存储模块执行对应 SQL。列表和搜索的结果由终端直接显示。

## 核心代码位置

| 阅读位置 | 负责的工作 |
| --- | --- |
| [memory_commands.py](../../../stepbot/knowledge/memory_commands.py) | `manage_memories()` 校验参数、分派子命令和格式化结果。 |
| [memory.py](../../../stepbot/knowledge/memory.py) | `list_entries()`、`search()`、`update()` 和 `delete()`。 |
| [test_memory.py](../../../tests/test_memory.py) | 分页、字面搜索和更新删除的测试。 |

## 核心代码逐段讲解

```python
entries = store.list_entries(page)
result = _format_entries(entries[:MEMORY_PAGE_SIZE], f"长期记忆 · 第 {page} 页")
if len(entries) > MEMORY_PAGE_SIZE:
    result += f"\n下一页：/memory list {page + 1}"
```

每页显示 20 条，SQL 取 21 条。第 21 条仅用来决定是否显示下一页提示。`search()` 用 MySQL 的 `LOCATE` 做字面子串搜索。`update()` 若遇到 MySQL 返回零行受影响，会再查该 ID 是否存在，以区分原文相同和记录不存在。

## Python 语法专题

- `entries[:MEMORY_PAGE_SIZE]` 是切片，取索引 0 到 19，类似 Java 的 `subList(0, 20)`。对列表切片会得到新列表。
- `fields = argument.split(maxsplit=1)` 可把「ID 加上任意带空格的内容」拆成两部分。
- `cursor.fetchone() is not None` 判断是否查到记录。`is` 比较对象身份，判断 `None` 时用它。

## 最小可运行示例

在已配置 MySQL 的 StepBot 对话中逐行输入：

```text
/remember phase4-memory-lab：练习分页和更新
/memory
/memory search phase4-memory-lab
```

从搜索结果记下自己的测试记录 ID。把以下 `ID` 换成那个数字，一次输入一条：

```text
/memory update ID phase4-memory-lab：更新后的记录
/memory search phase4-memory-lab
/memory delete ID
/memory search phase4-memory-lab
```

应先看到更新后的内容，删除后搜索不再返回这条记录。删除命令立即执行，请核对测试 ID。

## StepBot 动手练习与参考答案

用同样的文字连续更新两次，两次都应提示成功。若要检查偏好是否还进入新问答，删除后先用 `/new`，旧会话的聊天历史可能还提到它。

[上一课](../phase-4/30-long-term-memory.md) · [返回学习目录](../README.md) · [下一课](../phase-4/32-local-document-retrieval.md) · 功能提交 `d43ca84`
