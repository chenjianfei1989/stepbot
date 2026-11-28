# 第 01 节 跑通终端对话循环

写一个能持续接受输入、遇到退出指令就结束的 Python 程序。

## 本节讲解内容

- `input()` 返回一行字符串并去掉行尾换行。`strip()` 还会去掉首尾空白，适合识别命令。要保留用户原文，单独计算命令值。
- `while True` 和 `break` 可以对照 Java 的 `while (true)`。Python 用缩进确定代码块，`f"{value}"` 可以在字符串里插入表达式。
- `if __name__ == "__main__"` 把脚本启动和模块导入隔开。当前版本还用 `raise SystemExit(main())` 把返回值交给操作系统当作退出码。

## 功能是怎么跑起来的

早期版本每次先调用 `input()` 等待一行。普通输入走到 `print()` 回显，然后回到循环顶部。输入 `/exit` 或遇到输入结束时会走到 `break`，最后统一打印再见。当前版本把占位回复换成了 `Conversation.answer()`，入口的读取、分流和退出思路相同。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | `main()` 选择启动模式，`run_interactive()` 处理聊天命令和退出 | [app.py](../../../stepbot/cli/app.py) · [terminal.py](../../../stepbot/cli/terminal.py) |

## 核心代码逐段讲解

### 1. 读取、识别命令和回显

历史源码 `git show 4ac7f90:main.py`

```python
while True:
    try:
        message = input("你：")
    except (EOFError, KeyboardInterrupt):
        print()
        break

    if message.strip() == "/exit":
        break

    print(f"StepBot：收到「{message}」")
```

每次循环只读一行。`break` 结束当前循环，循环后面的告别语仍会执行。`message.strip()` 返回去掉首尾空白后的新字符串，变量 `message` 仍保留原输入。

### 2. 控制模块导入时的行为

历史源码 `git show 4ac7f90:main.py`

```python
if __name__ == "__main__":
    main()
```

直接运行文件时，Python 将 `__name__` 设为 `__main__`。从另一个模块导入这个文件时，条件不成立，导入过程也就不会弹出输入提示。

## Python 语法专题

### 缩进、分支与字符串插值

Java 用花括号框住代码块。Python 用冒号开始一个块，用缩进区分内部语句。`f"收到 {message}"` 在运行时求出花括号里表达式的值，再把它格式化到字符串里。

### 读取输入与输入结束

按 Enter 会提交当前一行，`input()` 会去掉末尾换行。标准输入已经关闭时会抛出 `EOFError`，Ctrl+C 后通常会出现 `KeyboardInterrupt`。早期版本把两种情况交给同一段退出处理。

## 最小可运行示例

将下方独立示例保存为 `demo_01.py`。在项目根目录用 `uv run python demo_01.py` 运行。

```python
for message in ["你好", "第二条消息", " /exit ", "不会处理"]:
    if message.strip() == "/exit":
        break
    print(f"StepBot：{message}")
```

打印前两条消息，随后退出循环。带空格的 `/exit` 也能识别。

## StepBot 动手练习与参考答案

用 `git show 4ac7f90:main.py` 查看占位回复版。在临时文件里用 `input()` 替换练习里的固定消息，输入两条消息后再退出。想一想，为什么应该只对命令调用 `strip()`？

**参考答案**

- `strip()` 适合用来识别命令。把清理后的值覆盖给原变量，会丢掉普通消息原本的首尾空白。
- `break` 跳出循环后还能执行告别语。若在这里直接 `return`，函数会立即结束。

[返回学习目录](../README.md) · 功能提交 `4ac7f90`
