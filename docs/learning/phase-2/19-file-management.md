# 第 19 节 查询、移动与删除工作区文件

理解文件信息查询与有副作用的操作如何共享路径检查。

## 跟做路线

1. **开跑前**　先做第 18 节。在临时练习目录准备源文件和已占用的目标名。
2. **读源码时**　比较查询、目标冲突、批准移动和拒绝删除时的文件状态。
3. **学完后**　能按步骤列出哪个路径存在，并指出哪一步真正修改了工作区。

## 本节讲解内容

- `file_info` 返回相对路径、字节数和修改时间。字节数可对照 Java `Files.size()`，中文字符的字节数和字符串长度经常不同。
- `move_file` 预览源和目标。目标已存在时拒绝执行，确认后还会复核源与目标路径。工具只处理单个普通文件。
- `delete_file` 会显示实际目标并要求确认，成功后永久删除。工具在确认后比较文件身份与修改时间，避免目标已换却仍按旧预览执行。

## 功能是怎么跑起来的

查信息时调用 `file_info`，工具读取文件状态后返回结构化数据。移动或删除则先展示路径，等用户确认再检查路径和文件状态，最后执行并报告结果。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | _file_info()、_move_file() 和 _delete_file() | [files.py](../../../stepbot/tools/files.py) · [file_changes.py](../../../stepbot/tools/file_changes.py) |
| 2 | ChatApp 的文件操作按钮 | [tui.py](../../../stepbot/cli/tui.py) |
| 3 | _show_reply() 的终端确认入口 | [terminal.py](../../../stepbot/cli/terminal.py) |

## 核心代码逐段讲解

### 1. 把文件状态转换成可显示的数据

当前源码 [files.py](../../../stepbot/tools/files.py)

```python
return json.dumps({
    "path": target.relative_to(workspace.WORKSPACE_ROOT).as_posix(),
    "size_bytes": version[2],
    "modified_at": datetime.fromtimestamp(version[3] / 1_000_000_000).astimezone().isoformat(),
}, ensure_ascii=False)
```

大小以字节计。文件修改时间原本以纳秒计，除以十亿后传给 `datetime.fromtimestamp()` 转为日期时间，然后补上本机时区。

### 2. 确认后再核对删除目标

当前源码 [file_changes.py](../../../stepbot/tools/file_changes.py)

```python
_confirm_tool(context, ToolProposal("永久删除文件", f"目标：{target}"))
if _workspace_path(arguments["path"]) != target or _file_version(target) != version:
    raise ToolError("文件路径或内容在确认期间发生变化，请重新发起操作。")
target.unlink()
```

用户确认后还要检查路径和文件状态。只有检查通过才调用 `unlink()`，它会删除文件本身。练习时只创建和删除测试文件。

## Python 语法专题

### 文件元数据与时间格式

`Path.stat()` 可以类比 Java 的 `Files.readAttributes()`。源码把文件身份、大小和修改时间组合成可比较的元组，用来发现确认期间发生的变化。

### `Path.rename()` 和 `unlink()`

两者作用不同，目标和文件状态检查放在操作之前。当前 Windows 分支调用 `rename()`，其他系统使用硬链接和移除旧路径来避免静默覆盖已有目标。

## 最小可运行示例

将下方独立示例保存为 `demo_19.py`。在项目根目录用 `uv run python demo_19.py` 运行。

```python
content = "你好"
assert len(content) == 2
assert len(content.encode("utf-8")) == 6
```

两个汉字在 UTF-8 下占六个字节。

## StepBot 动手练习与参考答案

在临时练习目录创建 `demo.txt` 和 `occupied.txt`。用 `file_info` 看大小，先尝试移到占用的名字，再移到一个新名字。对新文件分别测试拒绝和确认删除。

**参考答案**

- 文件大小和字符数可能不同。把带有汉字的测试文件放进工作区，工具给出的大小应与 UTF-8 实际字节数一致。
- 移动至已存在的名字会返回错误。移到空名称时，确认后可在旧位置找不到文件，在新位置看到相同内容。

[上一课](../phase-2/18-write-file.md) · [返回学习目录](../README.md) · [下一课](../phase-2/20-patch-file.md) · 功能提交 `89b4f02`
