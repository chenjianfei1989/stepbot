# 第 07 节 单次问答与标准输入

把 StepBot 当作一个能放进命令管道的程序使用。

## 读懂源码

- `argparse` 读取命令行参数。`--once` 传入普通文本，`--once -` 则用 `sys.stdin.read()` 读取直到输入结束。
- 单次模式会先拿到并保存完整回复，再把正文写到 stdout。错误和启用后的工具状态输出到 stderr，便于脚本从 stdout 取结果。
- 调用方可以通过退出码区分成功和失败。无效或空白输入返回非零退出码。

[main.py](../../../main.py) · [chat.py](../../../stepbot/chat.py)

## 最小练习

```powershell
uv run python main.py --once "用一句话解释生成器"
"用一句话解释字典" | uv run python main.py --once -
$LASTEXITCODE
```

每条命令独立输出一次回答并退出，成功时退出码为 0。

## 在 StepBot 中验证

在 PowerShell 7 把第二条改成两行文本的管道输入，确认模型收到的是一个问题。再用空字符串试一次，观察非零退出码。

[返回学习目录](../README.md) · 功能提交 `5c5a1ae`
