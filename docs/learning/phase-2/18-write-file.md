# 第 18 节 预览并确认文本写入

跟踪文件从提议、用户确认到真正落盘的全过程。

## 跟做路线

1. **开跑前**　沿用第 16 节的工作区概念，只使用可随时删掉的测试文件。
2. **读源码时**　在确认前后分别检查目标文件，沿着写入预览、审批回调和实际写入读代码。
3. **学完后**　拒绝时文件不出现，批准后内容与预览一致。

## 本节讲解内容

- `ToolProposal` 记录操作和预览。普通终端与 TUI 各自取得用户决定，工具本身只依赖确认回调。
- 工具先检查目标和大小，再展示完整内容。只有收到确认才写入同目录临时文件，随后发布到目标路径。
- 保存前重新检查目标身份和修改状态。拒绝、缺少确认入口或目标变化时，主操作返回错误。

## 功能是怎么跑起来的

模型提出待写路径和完整正文。工具准备确认预览，CLI 或 TUI 把它展示给用户。确认之后程序写临时文件，再发布到目标。用户拒绝时，工具把拒绝信息交回模型。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | _write_text()、_confirm_tool() 和 _replace_text_file() | [file_changes.py](../../../stepbot/tools/file_changes.py) · [types.py](../../../stepbot/tools/types.py) |
| 2 | ToolApproval，了解确认如何跨线程传回 | [turn.py](../../../stepbot/conversation/turn.py) |
| 3 | _show_reply() 中的 ToolApproval 分支 | [terminal.py](../../../stepbot/cli/terminal.py) |
| 4 | ChatApp._show_tool_approval() | [tui.py](../../../stepbot/cli/tui.py) |

## 核心代码逐段讲解

### 1. 预览目标和完整内容后才写

当前源码 [file_changes.py](../../../stepbot/tools/file_changes.py)

```python
try:
    if not target.parent.is_dir():
        raise ToolError("目标文件的父目录不存在。")
    version = _file_version(target)
    action = "覆盖文件" if version is not None else "创建文件"
    _confirm_tool(context, ToolProposal(
        action, f"目标：{target}\n内容（JSON 字符串）\n{json.dumps(content, ensure_ascii=False)}"
    ))
except OSError:
    raise ToolError("无法检查目标文件，请检查目录和权限。") from None
_replace_text_file(arguments["path"], target, data, version)
```

预览会指出是创建还是覆盖，且提供完整的 JSON 字符串内容。只有 `_confirm_tool()` 返回后才进入写入函数。

### 2. 写入临时文件后复核目标状态

当前源码 [file_changes.py](../../../stepbot/tools/file_changes.py)

```python
with NamedTemporaryFile(dir=target.parent, prefix=".stepbot-write-", delete=False) as stream:
    temporary = Path(stream.name)
    stream.write(data)
if _workspace_path(path) != target or _file_version(target) != version:
    raise ToolError("目标在确认期间发生变化，请重新发起操作。")
# 创建用硬链接原子占用文件名，避免覆盖确认后出现的同名文件。
if version is None:
    os.link(temporary, target)
else:
    temporary.replace(target)
```

先写到目标同目录的临时文件。确认前看到的目标状态会再次核对，创建和替换走不同的发布方式。

## Python 语法专题

### 条件表达式

`A if 条件 else B` 对应 Java `条件 ? A : B`。这里只用文件状态决定展示的操作名称。

### 上下文管理器与回调

`with` 负责关闭临时文件句柄，类似 `try-with-resources`。确认由 `context.approve_tool(proposal)` 回调获得，工具模块不依赖具体界面。

## 最小可运行示例

将下方独立示例保存为 `demo_18.py`。在项目根目录用 `uv run python demo_18.py` 运行。

```python
import json

content = "第一行\n第二行"
preview = json.dumps(content, ensure_ascii=False)
assert "\\n" in preview
assert json.loads(preview) == content
```

预览里的反斜杠加 n 可见，解码后仍是原始换行，方便核对准确内容。

## StepBot 动手练习与参考答案

启用写入工具，在测试目录里创建一个临时文本。第一次拒绝，确认目标不存在。第二次确认后核对字节内容。再试 `--once`，观察工具需要交互确认的提示。

**参考答案**

- 拒绝后，程序在调用 `_replace_text_file()` 之前抛出工具错误，因此拒绝创建时目标仍不存在，拒绝覆盖时原文件仍在。
- 普通命令行的 `y` 或 TUI 的确认按钮提供了明确的确认。`--once` 没有该交互回调，所以工具返回需要确认的提示。

[上一课](../phase-2/17-file-search.md) · [返回学习目录](../README.md) · [下一课](../phase-2/19-file-management.md) · 功能提交 `b5bd643`
