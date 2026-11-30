# 第 09 节 按名称选择模型服务

了解同一个程序如何为不同模型服务选择一套独立配置。

## 跟做路线

1. **开跑前**　先做第 08 节。先比较配置名，实际切换模型时才需要第二套有效配置。
2. **读源码时**　在 `model_config_names()` 对照默认和 `work` 的配置名，再跟到客户端构造。
3. **学完后**　能从 `--profile work` 解释这次请求为何读取另一套模型参数。

## 本节讲解内容

- `model_config_names()` 根据配置名拼出三项环境变量。`default` 使用 `STEPBOT_API_BASE` 等原有名称。
- 例如 `work` 使用 `STEPBOT_PROFILE_WORK_` 前缀。URL、模型 ID 和 API 密钥作为一组加载，可以来自同一服务的不同模型，也可以来自不同服务。
- 选定配置缺少必要字段时会报错。这个规则让配置错误能及时暴露，也避免把问题发给另一套模型。

## 功能是怎么跑起来的

`--profile work` 指定一套名字。配置模块把名字换算成三项键，模型客户端从对应字段取出地址、模型 ID 和密钥。对话、工具和会话保存继续走同一个入口，只有模型连接参数随 profile 不同。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | model_config_names()，看配置名前缀的生成 | [config.py](../../../stepbot/config.py) |
| 2 | .env 到模型实例的读取见 ModelClient.from_env() | [model.py](../../../stepbot/model.py) |
| 3 | main()，看 --profile 如何传给向导和模型 | [app.py](../../../stepbot/cli/app.py) |
| 4 | 示例文件中的 work 配置 | [.env.example](../../../.env.example) |

## 核心代码逐段讲解

### 1. 根据配置名生成环境变量键

当前源码 [config.py](../../../stepbot/config.py)

```python
def model_config_names(profile: str) -> tuple[str, str, str]:
    """返回指定模型配置对应的环境变量名。"""
    if profile.lower() == DEFAULT_PROFILE:
        prefix = "STEPBOT_"
    elif re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", profile) is None:
        raise ConfigError("模型配置名称须以英文字母开头，仅包含英文字母、数字和下划线。")
    else:
        prefix = f"STEPBOT_PROFILE_{profile.upper()}_"
    return f"{prefix}API_BASE", f"{prefix}MODEL", f"{prefix}API_KEY"
```

默认配置保留已有键名。其他名字验证通过后转为大写，用 `STEPBOT_PROFILE_` 前缀生成独立的一组键。

### 2. 按选定的配置创建模型

当前源码 [app.py](../../../stepbot/cli/app.py)

```python
model = ModelClient.from_env(args.profile)
tools = ToolRegistry.from_env(args.profile)
conversation = Conversation(model, SessionStore(), args.resume, tools)
```

同一个参数值进入模型与工具注册过程。启用了运行设置查询时，报告也会使用该配置名称。

## Python 语法专题

### `str.lower()` 与 `str.upper()`

Python 字符串是不可变对象，大小写转换会返回新值。用 Java `String.toUpperCase()` 可以理解这里的行为，原来的配置名仍可显示给用户。

### 返回多个键与变量解包

函数返回三个字符串组成的元组。调用方用 `base_name, model_name, key_name = ...` 按位置拆开。元组适合表达这组固定有序的结果。

## 最小可运行示例

将下方独立示例保存为 `demo_09.py`。在项目根目录用 `uv run python demo_09.py` 运行。

```python
from stepbot.config import model_config_names

default_base, _, _ = model_config_names("default")
work_base, work_model, work_key = model_config_names("work")
assert default_base == "STEPBOT_API_BASE"
assert work_key == "STEPBOT_PROFILE_WORK_API_KEY"
```

`work` 有独立的配置键，默认配置仍使用原键。

## StepBot 动手练习与参考答案

从项目根目录运行这段代码，然后执行 `uv run python main.py --configure --profile work`。若有另一套有效服务配置，填入对应密钥后用 `--profile work --once "回复 OK"` 试一轮。

**参考答案**

- `work` 的密钥应放在 `STEPBOT_PROFILE_WORK_API_KEY`。省略参数才会选择默认配置。
- 当只配了默认密钥却选择 `work`，程序会提示 `work` 对应的配置缺失。可以在请求前确定当前选用的是哪一组。

[上一课](../phase-1/08-config-wizard.md) · [返回学习目录](../README.md) · [下一课](../phase-1/10-terminal-ui.md) · 功能提交 `817e721`
