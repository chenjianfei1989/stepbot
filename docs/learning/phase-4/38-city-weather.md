# 第 38 节 按城市查询当前天气

## 跟做路线

1. **开跑前**　没网络时先跑文末固定响应测试。联调时启用天气工具并准备可用模型。
2. **读源码时**　把工具里取到的地点、坐标、单位对应到两次上游查询。
3. **学完后**　能区分查错地点与正常气温变化，并依据工具活动核对来源。

## 本节讲解内容

- 用 `get_weather` 查询当前天气，查看匹配地点和数据时间。
- 理解为什么需要先查城市坐标，再查当前天气。

## 功能是怎么跑起来的

模型发起一次 `get_weather` 调用。工具先清理城市名，向 Open-Meteo 的地名接口查询经纬度，经校验后再向天气接口请求当前数据。返回值包含匹配到的城市、当地时间、天气状况、气温、体感温度、湿度、风速和来源。遇到同名城市时，可以在问题里补充省份或国家。

## 核心代码位置

| 阅读位置 | 负责的工作 |
| --- | --- |
| [registry.py](../../../stepbot/tools/registry.py) | 根据 `STEPBOT_TOOL_WEATHER` 决定注册和审批。 |
| [weather.py](../../../stepbot/tools/weather.py) | `_current_weather()` 串起两次查询，`_get_json()` 处理 HTTP 和 JSON。 |
| [test_weather.py](../../../tests/test_weather.py) | 用固定响应验证坐标、地区、天气字段与权限。 |

## 核心代码逐段讲解

```python
latitude = _weather_number(location.get("latitude"))
longitude = _weather_number(location.get("longitude"))
if latitude is None or longitude is None or not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
    raise ToolError("天气服务返回的城市坐标无效。")
```

第一次查询拿到的地点信息必须有合法坐标，才进入第二次查询。后续请求用 `timezone="auto"` 取得目标城市的当地时间。天气现象由服务商返回代码，项目用映射表转换成中文描述。

## Python 语法专题

- `dict.get("latitude")` 在键缺失时返回 `None`。用 `is None` 区分缺失值和合法的零度坐标。
- `-90 <= latitude <= 90` 是链式比较，类似 Java 写 `-90 <= latitude && latitude <= 90`。
- `{field: _weather_number(current.get(field)) for field in CURRENT_FIELDS}` 是字典推导式，逐个字段校验并生成新字典，类似循环填充一个 `Map`。

## 最小可运行示例

在 `.env` 设 `STEPBOT_TOOL_WEATHER=allow`，然后在 PowerShell 运行 `uv run python main.py`。在 `你：` 后输入「请用天气工具查北京市当前天气，注明当地时间和数据来源」。

应看到 `get_weather` 工具活动，结果来源为 Open-Meteo。气温随查询时刻变化，复现时重点核对地点、时间和单位。

## StepBot 动手练习与参考答案

分别查询「法国巴黎」和「美国得克萨斯州巴黎」，核对匹配地区。如果模型没传下地名限定，可以从工具活动的城市和地区字段看到偏差，下一轮把国家或州写清楚。没有网络时也能验证两次请求的参数：

```powershell
uv run python -B -m unittest discover -s tests -p test_weather.py
```

[上一课](../phase-4/37-local-audio-transcription.md) · [返回学习目录](../README.md) · [下一课](../phase-5/39-local-skills.md) · 功能提交 `cdc1c2c`
