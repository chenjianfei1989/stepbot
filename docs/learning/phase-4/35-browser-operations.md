# 第 35 节 用终端操作浏览器测试页

## 跟做路线

1. **开跑前**　用项目自带的 HTML 和已安装的浏览器。浏览器启动方式见下文示例。
2. **读源码时**　在 `_run_commands()` 观察 `open`、`read` 和点击指令对同一页面的影响。
3. **学完后**　能复现点击后累计、重新打开后归零，以及未打开时的提示。

## 本节讲解内容

- 学会打开、读取、点击和重置项目的测试页。
- 理解多条命令如何复用同一个浏览器页面。

## 功能是怎么跑起来的

`--browser msedge` 走独立启动分支，通过 Playwright 在后台打开 Edge。输入 `open` 后，代码用项目自带的 HTML 设置页面内容。输入 `click` 时，Playwright 按角色和名称找到「加一」按钮，页面里的 JavaScript 更新计数，`read` 再从当前页面读取文字。

## 核心代码位置

| 阅读位置 | 负责的工作 |
| --- | --- |
| [arguments.py](../../../stepbot/cli/arguments.py) | 定义 `--browser` 和浏览器选项。 |
| [app.py](../../../stepbot/cli/app.py) | 把浏览器模式交给 `run_browser_demo()`。 |
| [browser_demo.py](../../../stepbot/browser/browser_demo.py) | `_run_commands()` 循环处理终端指令。 |
| [browser_demo.html](../../../stepbot/browser/browser_demo.html) | 按钮点击时更新页面计数。 |

## 核心代码逐段讲解

```python
page.get_by_role("button", name="加一", exact=True).click()
print(page.get_by_role("main").inner_text(), flush=True)
```

这两行分别来自 `click` 和 `read` 分支。精确按钮名用于定位控件，`inner_text()` 读取主区域的文本。命令循环持有同一个 `page`，因此后面读取的是已经点过按钮的页面。

## Python 语法专题

- `name="加一"`、`exact=True` 是关键字实参，调用处能直接读出参数含义。Java 通常用配置对象或 Builder 表达类似选项。
- `with closing(browser):` 在退出上下文时调用 `browser.close()`，可类比 Java 的 try-with-resources。
- `Path(__file__).with_suffix(".html")` 从当前 Python 模块找到同目录同名 HTML，启动目录变化时仍能找到它。

## 最小可运行示例

在项目根目录运行。Windows 上用已安装的 Edge：

```powershell
uv run --extra browser python main.py --browser msedge
```

在 `browser>` 后逐行输入：

```text
open
read
click
read
exit
```

两次读取应分别显示点击次数 0 和 1。已安装 Chrome 时也可把 `msedge` 换成 `chrome`。此模式无需配置模型或 MySQL。

## StepBot 动手练习与参考答案

点两次后输入 `open`，再 `read`。计数会回到 0，因为 `open` 会重新载入项目自带的 HTML。直接启动后先输入 `read`，则会提示先打开页面。

[上一课](../phase-4/34-read-public-web.md) · [返回学习目录](../README.md) · [下一课](../phase-4/36-browser-screenshot.md) · 功能提交 `c027494`
