# 第 09 节 按名称选择模型服务

了解同一个程序如何为不同模型服务选择一套独立配置。

## 读懂源码

- `model_config_names()` 根据配置名拼出三项环境变量。`default` 使用 `STEPBOT_API_BASE` 等原有名称。
- 例如 `work` 使用 `STEPBOT_PROFILE_WORK_` 前缀。URL、模型 ID 和 API 密钥作为一组加载，可以来自同一服务的不同模型，也可以来自不同服务。
- 选定配置缺少必要字段时会报错。这个规则让配置错误能及时暴露，也避免把问题发给另一套模型。

[config.py](../../../stepbot/config.py) · [model.py](../../../stepbot/model.py) · [main.py](../../../main.py) · [.env.example](../../../.env.example)

## 最小练习

```python
from stepbot.config import model_config_names

default_base, _, _default_key = model_config_names("default")
work_base, work_model, work_key = model_config_names("work")
assert default_base == "STEPBOT_API_BASE"
assert work_key == "STEPBOT_PROFILE_WORK_API_KEY"
```

`work` 有独立的配置键，默认配置仍使用原键。

## 在 StepBot 中验证

从项目根目录运行这段代码，然后执行 `uv run python main.py --configure --profile work`。若有另一套有效服务配置，填入对应密钥后用 `--profile work --once "回复 OK"` 试一轮。

[返回学习目录](../README.md) · 功能提交 `817e721`
