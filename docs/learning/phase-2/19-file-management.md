# 第 19 节 查询、移动与删除工作区文件

理解文件信息查询与有副作用的操作如何共享路径检查。

## 读懂源码

- `file_info` 返回相对路径、字节数和修改时间。字节数可对照 Java `Files.size()`，中文字符的字节数和字符串长度经常不同。
- `move_file` 预览源和目标。目标已存在时拒绝执行，确认后还会复核源与目标路径。工具只处理单个普通文件。
- `delete_file` 会显示实际目标并要求确认，成功后永久删除。工具在确认后比较文件身份与修改时间，避免目标已换却仍按旧预览执行。

[tools.py](../../../stepbot/tools.py) · [tui.py](../../../stepbot/tui.py) · [main.py](../../../main.py)

## 最小练习

```python
content = "你好"
assert len(content) == 2
assert len(content.encode("utf-8")) == 6
```

两个汉字在 UTF-8 下占六个字节。

## 在 StepBot 中验证

在临时练习目录创建 `demo.txt` 和 `occupied.txt`。用 `file_info` 看大小，先尝试移到占用的名字，再移到一个新名字。对新文件分别测试拒绝和确认删除。

[返回学习目录](../README.md) · 功能提交 `89b4f02`
