# 第 20 节 预览并应用文本补丁

理解旧文本定位、差异预览和冲突检查的关系。

## 跟做路线

1. **开跑前**　先做第 18 节的预览练习。在临时文档里放两处相同文字。
2. **读源码时**　先匹配重复文字，再加唯一上下文，对照查找、生成差异与应用的先后顺序。
3. **学完后**　匹配不唯一时原文不变，经批准的唯一匹配只改变预览中的位置。

## 本节讲解内容

- `patch_text_file` 输入相对路径、`old_text` 和 `new_text`。旧文本必须唯一匹配，空的新文本表示删除该片段。
- `unified_diff()` 负责展示 `-` 删除行和 `+` 新增行。程序先在内存构造新文本，再显示差异；纯 CRLF 文件的换行方式与 UTF-8 BOM 会保留。
- 确认后仍会再检查目标。旧文本不见了、匹配重叠多处，或原文件在确认过程中发生变化，都会阻止发布。

## 功能是怎么跑起来的

工具读取已有文本，查找一段能唯一定位的旧内容，然后在内存拼出新文本。差异预览显示删掉了什么和加了什么。用户确认之后，程序再次核对原文件，再写回工作区。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | _patch_text()、_patch_preview() 和 _replace_text_file() | [file_changes.py](../../../stepbot/tools/file_changes.py) |
| 2 | ToolApproval 与普通命令行、TUI 的确认入口 | [turn.py](../../../stepbot/conversation/turn.py) · [terminal.py](../../../stepbot/cli/terminal.py) · [tui.py](../../../stepbot/cli/tui.py) |

## 核心代码逐段讲解

### 1. 判断原文能否唯一定位

当前源码 [file_changes.py](../../../stepbot/tools/file_changes.py)

```python
match = text.find(old)
# 从首处匹配的下一个字符继续找，也能识别重叠的匹配。
if match < 0 or text.find(old, match + 1) >= 0:
    raise ToolError("补丁冲突：旧文本不存在或匹配多处，请提供能唯一定位的原文。")
if old == new:
    raise ToolError("补丁内容与原文相同。")
updated = text[:match] + new + text[match + len(old):]
```

`find()` 返回首个匹配位置，找不到是 `-1`。从首次位置的下一字符继续查，可发现重复匹配或重叠匹配。定位成功后，由前缀、替换文本和后缀拼成完整文件。

### 2. 展示差异后才落盘

当前源码 [file_changes.py](../../../stepbot/tools/file_changes.py)

```python
relative = target.relative_to(workspace.WORKSPACE_ROOT).as_posix()
_confirm_tool(context, ToolProposal("应用补丁", f"目标：{target}\n{_patch_preview(text, updated, relative)}"))
_replace_text_file(path, target, data, version)
```

预览由 `unified_diff()` 生成。确认回调返回后，程序用同一份预览对应的数据写入，且要求目标仍与读取时的状态相符。

## Python 语法专题

### 字符串切片按索引拼接

`text[:match]` 取修改之前的字，后面一个切片取修改之后的字。Java 里可分别用 `substring()` 表达前段和后段。两种字符串都是不可变的。

### 统一差异和换行

差异中的 `-`、`+` 分别标记旧行和新行。源码以旧文件的换行和编码处理常见 UTF-8 文本，纯 CRLF 和开头的 UTF-8 BOM 会保留。

## 最小可运行示例

将下方独立示例保存为 `demo_20.py`。在项目根目录用 `uv run python demo_20.py` 运行。

```python
from difflib import unified_diff

before = ["状态：草稿\n"]
after = ["状态：完成\n"]
patch = "".join(unified_diff(before, after, fromfile="before", tofile="after"))
assert "-状态：草稿" in patch and "+状态：完成" in patch
```

生成的统一差异清楚显示原行和新行。

## StepBot 动手练习与参考答案

给测试文档写两处相同的「草稿」。先让模型只用这个词匹配，确认报冲突。再指明一段唯一上下文，检查差异后确认应用。

**参考答案**

- 两处相同旧文本时，补丁无法确定目标，会在展示确认之前报告冲突。增加一行前后文可以让旧文本唯一。
- 确认过程中另一个程序改了文件，替换阶段会检测到变化。重新读取修改后的文件，再根据新内容准备补丁。

[上一课](../phase-2/19-file-management.md) · [返回学习目录](../README.md) · [下一课](../phase-2/21-trim-history.md) · 功能提交 `33996d0`
