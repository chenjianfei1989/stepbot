# 第 08 节 读取配置与交互式配置向导

理解配置覆盖顺序，并知道向导何时才会更新 `.env`。

## 读懂源码

- `_parse_settings()` 用 `partition("=")` 只切第一个等号，后面的等号仍属于值。解析范围是程序认识的配置项。
- `read_settings()` 的结果由默认值、文件和进程环境逐层决定，适合对照 Java 应用里多个 PropertySource 的覆盖规则。
- 向导校验地址和端口后保存。写入先落到同目录临时文件，再替换 `.env`；已有密钥和密码不会被打印。

[config.py](../../../stepbot/config.py) · [main.py](../../../main.py) · [.env.example](../../../.env.example)

## 最小练习

```python
assignment = "DEMO_KEY=left=right"
name, separator, value = assignment.partition("=")

assert separator == "="
assert name == "DEMO_KEY" and value == "left=right"
```

第一个等号拆分键和值，值里的等号保持原样。

## 在 StepBot 中验证

在项目目录运行 `uv run python main.py --configure`。先观察已有配置如何提示，再按 Ctrl+C 取消。检查向导中为什么只有通过所有校验后才调用 `_save_settings()`。

[返回学习目录](../README.md) · 功能提交 `2674a87`
