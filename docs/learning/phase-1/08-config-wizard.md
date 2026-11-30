# 第 08 节 读取配置与交互式配置向导

理解配置覆盖顺序，并知道向导何时才会更新 `.env`。

## 跟做路线

1. **开跑前**　可先跑本节的本地示例。启动真实向导时，用 Ctrl+C 结束观察。
2. **读源码时**　在 `read_settings()` 跟踪同名测试项的取值顺序，在向导里找到最终写入位置。
3. **学完后**　能解释环境变量如何覆盖文件值，以及取消前何时尚未写入。

## 本节讲解内容

- `_parse_settings()` 用 `partition("=")` 只切第一个等号，后面的等号仍属于值。解析范围是程序认识的配置项。
- `read_settings()` 的结果由默认值、文件和进程环境逐层决定，适合对照 Java 应用里多个 PropertySource 的覆盖规则。
- 向导校验地址和端口后保存。写入先落到同目录临时文件，再替换 `.env`；已有密钥和密码不会被打印。

## 功能是怎么跑起来的

平常启动时程序把默认值、项目 `.env` 与当前进程变量合并。启动配置向导时，终端逐项询问并验证新值。保存前重新读取原文件，确认用户填写期间它仍未变化，再用临时文件替换。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | _parse_settings()、read_settings() 和 _save_settings() | [config.py](../../../stepbot/config.py) |
| 2 | `main()` 的 `--configure` 分支与 `run_configuration()` | [app.py](../../../stepbot/cli/app.py) · [admin.py](../../../stepbot/cli/admin.py) |
| 3 | 配置项及默认值 | [.env.example](../../../.env.example) |

## 核心代码逐段讲解

### 1. 合并配置时的覆盖顺序

当前源码 [config.py](../../../stepbot/config.py)

```python
def read_settings(defaults: dict[str, str]) -> dict[str, str]:
    """按进程环境变量、项目 .env、默认值的顺序读取配置。"""
    if all(name in os.environ for name in defaults):
        return {name: os.environ[name] for name in defaults}
    settings = _parse_settings(_read_env_file() or "", defaults)
    # 用当前进程的同名环境变量覆盖文件里的值。
    return {
        name: os.environ.get(name, value) for name, value in settings.items()
    }
```

涉及的字段都已在进程环境中设置时，直接读取这些值。否则先读取并解析 `.env`，随后仍以同名进程变量为准。

### 2. 保存前检测已发生的外部修改

当前源码 [config.py](../../../stepbot/config.py)

```python
if _read_env_file() != original:
    raise ConfigError(".env 在配置期间已被修改，请重新运行配置向导。")
temporary_path.replace(ENV_FILE)
```

原内容用于检测配置向导打开期间的文件变更。若发生变化，保留用户在其他编辑器中写入的内容。

## Python 语法专题

### `partition()` 和元组解包

`partition("=")` 固定返回左侧、分隔符和右侧三个值。以 Java 的 `indexOf('=')` 加两次 `substring()` 类比，Python 用一行得到三项结果。

### 字典推导式和 PEP 584 字典并集

`{name: ... for name, value in settings.items()}` 为每个字段计算最后取值。配置向导中的 `model_defaults | DB_DEFAULTS | TOOL_DEFAULTS` 生成新的合并字典，重复键取右侧的值。

## 最小可运行示例

将下方独立示例保存为 `demo_08.py`。在项目根目录用 `uv run python demo_08.py` 运行。

```python
assignment = "DEMO_KEY=left=right"
name, separator, value = assignment.partition("=")

assert separator == "="
assert name == "DEMO_KEY" and value == "left=right"
```

第一个等号拆分键和值，值里的等号保持原样。

## StepBot 动手练习与参考答案

在项目目录运行 `uv run python main.py --configure`。先观察已有配置如何提示，再按 Ctrl+C 取消。检查向导中为什么只有通过所有校验后才调用 `_save_settings()`。

**参考答案**

- 直接回车使用向导显示的原值或默认值。环境变量依然优先，临时覆盖不会自动改写 `.env`。
- 按 Ctrl+C 会中断当前向导，`_save_settings()` 尚未调用。已有模型密钥及数据库密码仍保留在文件中。

[上一课](../phase-1/07-single-shot.md) · [返回学习目录](../README.md) · [下一课](../phase-1/09-model-profiles.md) · 功能提交 `2674a87`
