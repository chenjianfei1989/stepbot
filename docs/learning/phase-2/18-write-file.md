# 第 18 节 预览并确认文本写入

跟踪文件从提议、用户确认到真正落盘的全过程。

## 读懂源码

- `FileProposal` 记录操作和预览。普通终端与 TUI 各自取得用户决定，工具本身只依赖确认回调。
- 工具先检查目标和大小，再展示完整内容。只有收到确认才写入同目录临时文件，随后发布到目标路径。
- 保存前重新检查目标身份和修改状态。拒绝、缺少确认入口或目标变化时，主操作返回错误。

[tools.py](../../../stepbot/tools.py) · [chat.py](../../../stepbot/chat.py) · [main.py](../../../main.py) · [tui.py](../../../stepbot/tui.py)

## 最小练习

```python
import json

content = "第一行\n第二行"
preview = json.dumps(content, ensure_ascii=False)
assert "\\n" in preview
assert json.loads(preview) == content
```

预览里的反斜杠加 n 可见，解码后仍是原始换行，方便核对准确内容。

## 在 StepBot 中验证

启用写入工具，在测试目录里创建一个临时文本。第一次拒绝，确认目标不存在。第二次确认后核对字节内容。再试 `--once`，观察工具需要交互确认的提示。

[返回学习目录](../README.md) · 功能提交 `b5bd643`
