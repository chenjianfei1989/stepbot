# 第 17 节 列出文件与搜索文本

理解文件名筛选和文件内容搜索是两种不同的操作。

## 跟做路线

1. **开跑前**　先了解第 16 节的工作区路径。用确定存在的源码作为搜索对象。
2. **读源码时**　搜索 `class Conversation`，再改成小写，对照文件过滤与字面匹配。
3. **学完后**　能用返回的路径和行号打开原文，解释两次搜索为何不同。

## 本节讲解内容

- `list_files` 用 `fnmatch` 筛选文件名，例如 `*.py`，`directory` 单独指定子目录。遍历跳过符号链接和目录联接。
- `search_text` 对 UTF-8 文本做区分大小写的字面匹配。`enumerate(lines, 1)` 把用户习惯的 1 起始行号直接交给结果。
- 结果带有 `truncated` 和 `skipped`。扫描上限是 2000 项，最多返回 50 条。解码失败或超限的文本文件会跳过。

## 功能是怎么跑起来的

列表和搜索共用递归遍历逻辑。先用 `directory` 缩小范围，用 `pattern` 筛选文件名。列表直接返回路径，搜索继续读文本并填入匹配行号。结果中会标明是否触及上限。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | _find_files() 和 _is_direct_path() | [files.py](../../../stepbot/tools/files.py) · [workspace.py](../../../stepbot/tools/workspace.py) |
| 2 | `LIST_FILES`、`SEARCH_TEXT` 与启动时的工具装配 | [files.py](../../../stepbot/tools/files.py) · [setup.py](../../../stepbot/tools/setup.py) |

## 核心代码逐段讲解

### 1. 筛选文件名并决定是否继续读内容

当前源码 [files.py](../../../stepbot/tools/files.py)

```python
if not fnmatch(name, pattern):
    continue
target = current_path / name
if _is_private_path(target) or not _is_direct_path(target) or not target.is_file():
    continue
relative = target.relative_to(workspace.WORKSPACE_ROOT).as_posix()
if not search_text:
    matches.append({"path": relative})
    continue
```

文件名先通过通配规则，再确认目标是一份普通文件。纯列表模式加入一个 `path` 即可，搜索模式会继续进入文件读取分支。

### 2. 给匹配行附上从 1 开始的编号

当前源码 [files.py](../../../stepbot/tools/files.py)

```python
for number, line in enumerate(text.splitlines(), 1):
    if query in line:
        if len(matches) >= MAX_SEARCH_RESULTS:
            truncated = True
            break
        matches.append({"path": relative, "line": number})
```

一轮同时拿到编号和文本，通过 `query in line` 做字面匹配。结果记录相对路径和行号，便于定位真实源码。

## Python 语法专题

### `fnmatch` 和子字符串查找

`*.py` 是文件名通配模式，`class Conversation` 是文本关键词。`in` 对字符串检测子串，可以对照 Java 的 `contains()`。当前工作区搜索区分大小写。

### `enumerate()`、序对解包与切片赋值

`enumerate(lines, 1)` 迭代产生 `(编号, 行)`。遍历时用 `folders[:] = ...` 修改 `os.walk()` 所持有的目录列表本身，因此筛掉的目录不会继续递归。

## 最小可运行示例

将下方独立示例保存为 `demo_17.py`。在项目根目录用 `uv run python demo_17.py` 运行。

```python
from fnmatch import fnmatch

lines = ["from typing import TypedDict", "class ChatMessage(TypedDict):"]
assert fnmatch("model.py", "*.py")
assert [number for number, line in enumerate(lines, 1)
        if "class " in line] == [2]
```

文件名模式匹配成功，内容匹配发生在第 2 行。

## StepBot 动手练习与参考答案

启用搜索，要求在 `stepbot` 的 `*.py` 里找 `class Conversation`。打开返回的路径与行号核对。再搜索小写 `class conversation`，比较字面匹配的结果。

**参考答案**

- 正常搜索会返回 `stepbot/conversation/chat.py` 和 `class Conversation` 所在行。代码增加注释后行号可能变化，应以本次工具输出为准。
- 小写关键词可能没有结果，因为匹配区分大小写。`truncated=true` 则表示结果到达限制，可以缩小目录或文件名范围。

[上一课](../phase-2/16-read-file.md) · [返回学习目录](../README.md) · [下一课](../phase-2/18-write-file.md) · 功能提交 `73b5c40`
