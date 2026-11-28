# 第 36 节 截取当前浏览器页面

## 本节讲解内容

- 保存点击前后的页面，核对图片和终端显示的路径。
- 理解截图位置、文件名和异常处理。

## 功能是怎么跑起来的

`screenshot` 复用当前的 Playwright 页面。只有 `open` 成功后才能截图。命令将整页保存为 PNG，在终端打印文件的绝对路径。文件保存在启动目录下的 `output/playwright/`，每次截图单独命名。

## 核心代码位置

| 阅读位置 | 负责的工作 |
| --- | --- |
| [browser_demo.py](../../../stepbot/browser/browser_demo.py) | `_run_commands()` 检查页面状态，`_save_screenshot()` 创建目录并保存 PNG。 |
| [.gitignore](../../../.gitignore) | 忽略项目里的本地截图目录。 |

## 核心代码逐段讲解

```python
directory = Path.cwd() / "output" / "playwright"
directory.mkdir(parents=True, exist_ok=True)
path = directory / f"stepbot-{uuid4().hex}.png"
page.screenshot(path=path, full_page=True)
```

`Path.cwd()` 取启动时的工作位置。这里把 PNG 留在当前工作目录，读取测试页则按模块位置找文件。UUID 给每次截图一个独立名字，`full_page=True` 要求保存整页。

## Python 语法专题

- `Path` 上的 `/` 拼接路径，类似 Java 的 `Path.resolve()`。
- `mkdir(parents=True, exist_ok=True)` 会补齐父目录，目标已经是目录也允许继续，类似 `Files.createDirectories()`。
- f-string 会先求出花括号中的表达式，再插入字符串。`uuid4().hex` 生成不带连字符的十六进制表示。

## 最小可运行示例

从项目根目录启动 `uv run --extra browser python main.py --browser msedge`。在 `browser>` 后逐行输入：

```text
open
screenshot
click
screenshot
exit
```

复制终端打印的两个路径并打开图片。第一张显示点击次数 0，第二张显示 1。两条路径的文件名应不同。

## StepBot 动手练习与参考答案

重新启动后，在 `open` 之前输入 `screenshot`。应看到打开页面的提示，并且本次未生成图片。打开后连续截图两次，应该看到两个独立路径，即使页面内容相同。

[返回学习目录](../README.md) · 功能提交 `f03b4ef`
