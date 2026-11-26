# 第 17 节 列出文件与搜索文本

理解文件名筛选和文件内容搜索是两种不同的操作。

## 读懂源码

- `list_files` 用 `fnmatch` 筛选文件名，例如 `*.py`，`directory` 单独指定子目录。遍历跳过符号链接和目录联接。
- `search_text` 对 UTF-8 文本做区分大小写的字面匹配。`enumerate(lines, 1)` 把用户习惯的 1 起始行号直接交给结果。
- 结果带有 `truncated` 和 `skipped`。扫描上限是 2000 项，最多返回 50 条。解码失败或超限的文本文件会跳过。

[tools.py](../../../stepbot/tools.py) · [config.py](../../../stepbot/config.py)

## 最小练习

```python
from fnmatch import fnmatch

lines = ["from typing import TypedDict", "class ChatMessage(TypedDict):"]
assert fnmatch("model.py", "*.py")
assert [number for number, line in enumerate(lines, 1)
        if "class " in line] == [2]
```

文件名模式匹配成功，内容匹配发生在第 2 行。

## 在 StepBot 中验证

启用搜索，要求在 `stepbot` 的 `*.py` 里找 `class Conversation`。打开返回的路径与行号核对。再搜索小写 `class conversation`，比较字面匹配的结果。

[返回学习目录](../README.md) · 功能提交 `73b5c40`
