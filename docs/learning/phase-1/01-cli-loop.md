# 第 01 节 跑通终端对话循环

写一个能持续接受输入、遇到退出指令就结束的 Python 程序。

## 跟做路线

1. **开跑前**　只需 Python。运行本节回显程序时可完全离线。
2. **读源码时**　在终端分别输入普通文本和带空格的退出命令，再对照当前代码中的 `input()`、`command = message.strip()` 和 `_show_reply()`。
3. **学完后**　能指出哪条分支会调用模型，并解释普通输入的首尾空格为何保留。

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

在项目根目录把下面的代码保存为 `demo_01.py`。回到 PowerShell，运行 `python demo_01.py`。这个小程序沿用历史版本的输入、分支和回显，用第 01 节开头讲过的语法就能读完。

```python
while True:
    try:
        message = input("你：")
    except (EOFError, KeyboardInterrupt):
        print()
        break

    command = message.strip()
    if command == "/exit":
        break

    print(f"StepBot：收到「{message}」")

print("StepBot：再见！")
```

先输入两边各留一个空格的 ` hello `，再输入两边也各留一个空格的 ` /exit `。除输入提示外，程序应显示这两条输出。

```text
StepBot：收到「 hello 」
StepBot：再见！
```

现在把 `print()` 中的 `{message}` 改成 `{command}`，重跑同样的输入。预期回显变成 `收到「hello」`，退出行为保持一致，因为判断始终使用 `command`。

## StepBot 动手练习与参考答案

先恢复 `{message}`，再拿同样的两条输入去读当前代码。用编辑器查找方法名即可，读到会话收到普通消息为止。

```text
main.py
  -> cli/app.py 的 main()
  -> cli/terminal.py 的 run_interactive()
       普通输入 -> _show_reply() -> Conversation.answer()
       /exit    -> break -> 告别语
```

1. 在 [main.py](../../../main.py) 找到 `main` 的导入位置，再跳到 [app.py](../../../stepbot/cli/app.py) 中调用 `run_interactive()` 的分支。
2. 在 [terminal.py](../../../stepbot/cli/terminal.py) 找到 `run_interactive()` 内的 `input("你：")`，分别用手指沿着 ` hello ` 和 ` /exit ` 往下跟。
3. 在 `_show_reply()` 中找到 `conversation.answer(...)`。说明普通文本交给它的是哪个变量，退出命令又在哪一行结束本轮。

**参考答案**　普通文本通过 `_show_reply(conversation, message)` 交给会话，`message` 仍有首尾空格。退出时使用处理后的 `command` 做比较，命中后执行 `break`，因此本轮在进入回复逻辑前就结束。

[返回学习目录](../README.md) · [下一课](../phase-1/02-model-request.md) · 功能提交 `4ac7f90`
