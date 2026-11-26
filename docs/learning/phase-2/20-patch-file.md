# 第 20 节 预览并应用文本补丁

理解旧文本定位、差异预览和冲突检查的关系。

## 读懂源码

- `patch_text_file` 输入相对路径、`old_text` 和 `new_text`。旧文本必须唯一匹配，空的新文本表示删除该片段。
- `unified_diff()` 负责展示 `-` 删除行和 `+` 新增行。程序先在内存构造新文本，再显示差异；纯 CRLF 文件的换行方式与 UTF-8 BOM 会保留。
- 确认后仍会再检查目标。旧文本不见了、匹配重叠多处，或原文件在确认过程中发生变化，都会阻止发布。

[tools.py](../../../stepbot/tools.py) · [chat.py](../../../stepbot/chat.py)

## 最小练习

```python
from difflib import unified_diff

before = ["状态：草稿\n"]
after = ["状态：完成\n"]
patch = "".join(unified_diff(before, after, fromfile="before", tofile="after"))
assert "-状态：草稿" in patch and "+状态：完成" in patch
```

生成的统一差异清楚显示原行和新行。

## 在 StepBot 中验证

给测试文档写两处相同的「草稿」。先让模型只用这个词匹配，确认报冲突。再指明一段唯一上下文，检查差异后确认应用。

[返回学习目录](../README.md) · 功能提交 `33996d0`
