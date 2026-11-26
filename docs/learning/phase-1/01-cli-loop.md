# 第 01 节 跑通终端对话循环

写一个能持续接受输入、遇到退出指令就结束的 Python 程序。

## 读懂源码

- `input()` 返回一行字符串并去掉行尾换行。`strip()` 还会去掉首尾空白，适合识别命令。要保留用户原文，单独计算命令值。
- `while True` 和 `break` 可以对照 Java 的 `while (true)`。Python 用缩进确定代码块，`f"{value}"` 可以在字符串里插入表达式。
- `if __name__ == "__main__"` 把脚本启动和模块导入隔开。当前版本还用 `raise SystemExit(main())` 把返回值交给操作系统当作退出码。

[main.py](../../../main.py)

## 最小练习

```python
for message in ["你好", "第二条消息", " /exit ", "不会处理"]:
    if message.strip() == "/exit":
        break
    print(f"StepBot：{message}")
```

打印前两条消息，随后退出循环。带空格的 `/exit` 也能识别。

## 在 StepBot 中验证

用 `git show 4ac7f90:main.py` 查看占位回复版。在临时文件里用 `input()` 替换练习里的固定消息，输入两条消息后再退出。想一想，为什么应该只对命令调用 `strip()`？

[返回学习目录](../README.md) · 功能提交 `4ac7f90`
