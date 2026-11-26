# 第 16 节 读取工作区文本与指定行

分清程序的启动目录、源码目录和模型传入的相对路径。

## 读懂源码

- 当前版本以 `Path.cwd().resolve()` 为工作区根。可以把它类比 JVM 的当前工作目录。IDE 的 Working directory 会影响它。
- `_workspace_path()` 解析路径，再判断最终路径仍位于根目录。目录联接指到外面时，解析后的边界检查会拒绝读取。
- 工具只读取最多 64 KiB 的 UTF-8 文本。行号从 1 开始且包含结束行，转换成 Python 切片是 `lines[start - 1 : end]`。

[tools.py](../../../stepbot/tools.py) · [.env.example](../../../.env.example)

## 最小练习

```python
lines = "第一行\r\n第二行\r\n第三行\n".splitlines(keepends=True)
start, end = 2, 2
assert "".join(lines[start - 1 : end]) == "第二行\r\n"
```

`keepends=True` 保留原有换行，取第 2 行时包含它的换行符。

## 在 StepBot 中验证

启用读取，从项目根目录启动，请 StepBot 读 `stepbot/chat.py` 的第 1 行。再对一个你创建的测试文件验证 `../` 会被拒绝。只使用愿意发送给所配置模型的文件。

[返回学习目录](../README.md) · 功能提交 `eb3411f`
