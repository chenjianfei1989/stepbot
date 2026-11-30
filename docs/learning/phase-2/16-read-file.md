# 第 16 节 读取工作区文本与指定行

分清程序的启动目录、源码目录和模型传入的相对路径。

## 跟做路线

1. **开跑前**　准备工作区内的测试文本。真实工具调用沿用第 12 节运行方式。
2. **读源码时**　先读一行，再试无效行号，跟踪路径校验与行号如何进入读取结果。
3. **学完后**　能打开原文件核对返回内容与行号，并指出无效请求在哪一步停止。

## 本节讲解内容

- 当前版本以 `Path.cwd().resolve()` 为工作区根。可以把它类比 JVM 的当前工作目录。IDE 的 Working directory 会影响它。
- `_workspace_path()` 解析路径，再判断最终路径仍位于根目录。目录联接指到外面时，解析后的边界检查会拒绝读取。
- 工具只读取最多 64 KiB 的 UTF-8 文本。行号从 1 开始且包含结束行，转换成 Python 切片是 `lines[start - 1 : end]`。

## 功能是怎么跑起来的

模型提交相对于启动目录的文件路径。工具先检查路径属于工作区，再读入有大小限制的 UTF-8 文本。给了行号时，只把指定范围拼回字符串并交给模型。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | _workspace_path()、_read_text_bytes() 和 _read_text() | [workspace.py](../../../stepbot/tools/workspace.py) · [files.py](../../../stepbot/tools/files.py) |
| 2 | STEPBOT_TOOL_READ_FILE 的默认值与示例 | [.env.example](../../../.env.example) |

## 核心代码逐段讲解

### 1. 用真实路径检查读取边界

当前源码 [workspace.py](../../../stepbot/tools/workspace.py)

```python
try:
    target = (WORKSPACE_ROOT / relative).resolve()
except (OSError, RuntimeError):
    raise ToolError("无法解析工作区路径。") from None
# 使用解析后的实际路径检查边界，防止目录联接或符号链接指向外部。
if not target.is_relative_to(WORKSPACE_ROOT):
    raise ToolError("只允许读取 StepBot 启动目录及其子目录中的文件。")
return target
```

目录联接或符号链接可能让一个相对路径最终落在工作区外。`resolve()` 之后再检查父子关系，能阻止这类越界。

### 2. 把用户行号换成 Python 切片

当前源码 [files.py](../../../stepbot/tools/files.py)

```python
lines = text.splitlines(keepends=True)
if start > len(lines):
    raise ToolError("起始行超出文件行数。")
return "".join(lines[start - 1 : end])
```

用户从 1 开始计数，Python 切片从 0 开始并排除右边界。取第 2 到第 2 行时，切片是 `[1:2]`，正好包含一行。

## Python 语法专题

### `pathlib` 中的 `/`

两个部分使用 `/` 可以拼成路径。它是 `Path` 对运算符的重载，可类比 Java 的 `base.resolve(relative)`。项目用 `Path.cwd()` 决定文件工具的根。

### 解码与换行保留

字节通过 `utf-8-sig` 解码，支持开头可选的 UTF-8 BOM。`splitlines(keepends=True)` 保留行尾，这样取出的文本仍保留原来的换行。

## 最小可运行示例

将下方独立示例保存为 `demo_16.py`。在项目根目录用 `uv run python demo_16.py` 运行。

```python
lines = "第一行\r\n第二行\r\n第三行\n".splitlines(keepends=True)
start, end = 2, 2
assert "".join(lines[start - 1 : end]) == "第二行\r\n"
```

`keepends=True` 保留原有换行，取第 2 行时包含它的换行符。

## StepBot 动手练习与参考答案

启用读取，从项目根目录启动，请 StepBot 读 `stepbot/conversation/chat.py` 的第 1 行。再对一个你创建的测试文件验证 `../` 会被拒绝。只使用愿意发送给所配置模型的文件。

**参考答案**

- 从项目根目录启动时，相对路径应是 `stepbot/conversation/chat.py`。如果启动目录改变，就要相应调整相对路径。
- `../` 或解析后落到外部的路径会被拒绝。命令只会把成功读取的文本交给你配置的模型。

[上一课](../phase-2/15-datetime-wait.md) · [返回学习目录](../README.md) · [下一课](../phase-2/17-file-search.md) · 功能提交 `eb3411f`
