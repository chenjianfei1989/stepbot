# 第 44 节 加载 Python 扩展并注册工具

## 跟做路线

1. **开跑前**　建议先做第 23 节；真实终端演示只加载仓库自带的 `text_stats`。
2. **读源码时**　从扩展模块的注册函数读到 `Tool` 实例，再观察它如何进入工具列表和审批。
3. **学完后**　能用含两个空格的输入核对字符数与词数，并指出停用扩展后为什么列表会变化。

## 本节讲解内容

- 按配置加载本地模块，实现 `register_tools()`。
- 验证扩展工具在正式执行前仍要经过终端审批。

## 功能是怎么跑起来的

启动时按 `STEPBOT_PYTHON_EXTENSIONS` 中的模块名找到 `extensions/<模块名>.py`。扩展返回 `Tool` 列表或元组。加载器生成带模块前缀的工具名，随后把定义交给和内置工具相同的注册表。扩展函数在 StepBot 进程内运行，模块顶层代码在加载时执行，所以只配置自己信任的代码。

## 核心代码位置

| 阅读位置 | 负责的工作 |
| --- | --- |
| [loader.py](../../../stepbot/extensions/loader.py) | 用 `importlib` 加载模块并验证注册结果。 |
| [setup.py](../../../stepbot/tools/setup.py) | 将配置中的扩展工具加入注册表。 |
| [text_stats.py](../../../extensions/text_stats.py) | 声明 `Tool`，统计原文字符数和词数。 |
| [types.py](../../../stepbot/tools/types.py) | 定义参数字典、处理函数和工具上下文。 |
| [registry.py](../../../stepbot/tools/registry.py) | 在请求执行前用终端确认。 |

## 核心代码逐段讲解

```python
module = module_from_spec(spec)
sys.modules[import_name] = module
spec.loader.exec_module(module)
register_tools = getattr(module, "register_tools", None)
```

先创建模块对象，再执行文件内容。`getattr()` 从模块取注册函数。在工具扩展里，实现这个函数并返回类型明确的 `Tool`，就能让 StepBot 展示参数并调用对应处理函数。

## Python 语法专题

- 动态加载模块类似 Java 的类加载机制。这里按文件路径加载并执行模块顶层代码，然后显式调用注册函数。
- `getattr(module, "register_tools", None)` 在成员不存在时返回默认值，可类比通过反射查找可选扩展入口。
- `(Tool(...),)` 是单元素元组，末尾逗号不可省略。扩展可以用这个形式返回一个工具。

## 最小可运行示例

在 `.env` 设置 `STEPBOT_PYTHON_EXTENSIONS=text_stats`，再运行 `uv run python main.py`。在 `你：` 后输入「请用 Python 扩展工具统计原文 `Python Java` 的字符数和词数」。

看到 `ext_text_stats_count` 的参数预览后输入 `y`，工具应返回 `{"characters": 11, "words": 2}`。原文的空格也占一个字符。

## StepBot 动手练习与参考答案

用含两个空格的原文 `Python  Java` 直接测试 `_count()`，预期 12 个字符、2 个词。`len(text)` 计算字符串长度，`split()` 按连续空白切分，两个空格仍是一个分隔区间。把配置清空后重启，扩展工具应从列表消失。

[上一课](../phase-5/43-remote-mcp.md) · [返回学习目录](../README.md) · [下一课](../phase-5/45-extension-events.md) · 功能提交 `6964c68`
