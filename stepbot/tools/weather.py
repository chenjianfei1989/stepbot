"""用城市名查询 Open-Meteo 的当前天气。"""

import json
import math
import re
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from .types import Tool, ToolContext, ToolError


GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
REQUEST_TIMEOUT_SECONDS = 6
MAX_RESPONSE_BYTES = 16 * 1024
CURRENT_FIELDS = ("temperature_2m", "apparent_temperature", "relative_humidity_2m", "wind_speed_10m", "weather_code")
WEATHER_CONDITIONS = {
    0: "晴", 1: "大致晴朗", 2: "局部多云", 3: "阴", 45: "雾", 48: "雾凇",
    51: "小毛毛雨", 53: "中等毛毛雨", 55: "较强毛毛雨", 56: "轻度冻毛毛雨", 57: "较强冻毛毛雨",
    61: "小雨", 63: "中雨", 65: "大雨", 66: "小冻雨", 67: "大冻雨",
    71: "小雪", 73: "中雪", 75: "大雪", 77: "雪粒", 80: "小阵雨", 81: "中阵雨", 82: "强阵雨",
    85: "小阵雪", 86: "大阵雪", 95: "雷暴", 96: "雷暴伴小冰雹", 97: "强雷暴", 99: "雷暴伴大冰雹",
}


def _get_json(url: str, params: dict[str, str | int | float], context: ToolContext) -> dict[str, object]:
    """请求固定的天气服务，并限制读取的响应大小。"""
    if context.check_cancelled is not None:
        context.check_cancelled()
    try:
        with urlopen(f"{url}?{urlencode(params)}", timeout=REQUEST_TIMEOUT_SECONDS) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ToolError("天气服务返回的数据过大。")
        payload = json.loads(raw)
    except HTTPError as error:
        error.close()
        if error.code == 429:
            raise ToolError("天气查询过于频繁，请稍后再试。") from None
        raise ToolError("天气服务暂时不可用，请稍后再试。") from None
    except URLError as error:
        if isinstance(error.reason, TimeoutError):
            raise ToolError("天气查询超时，请稍后再试。") from None
        raise ToolError("无法连接天气服务，请检查网络。") from None
    except TimeoutError:
        raise ToolError("天气查询超时，请稍后再试。") from None
    except (OSError, HTTPException):
        raise ToolError("读取天气数据失败，请检查网络。") from None
    except (ValueError, RecursionError):
        raise ToolError("天气服务返回了无法识别的数据。") from None
    if context.check_cancelled is not None:
        context.check_cancelled()
    if not isinstance(payload, dict) or payload.get("error"):
        raise ToolError("天气服务返回了无法识别的数据。")
    return payload


def _weather_number(value: object) -> int | float | None:
    """保留有效数值，将缺失或无效的天气字段表示为 None。"""
    if type(value) is int or (type(value) is float and math.isfinite(value)):
        return value
    return None


def _current_weather(arguments: dict[str, object], context: ToolContext) -> str:
    """定位城市，再按当地时区查询当前天气。"""
    city = arguments.get("city")
    if arguments.keys() - {"city", "country_code"} or not isinstance(city, str) or not 2 <= len(city.strip()) <= 80:
        raise ToolError("请提供 2 到 80 个字符的城市名 city，可选参数为 country_code。")
    country = arguments.get("country_code")
    if "country_code" in arguments and (not isinstance(country, str) or not re.fullmatch(r"[A-Za-z]{2}", country)):
        raise ToolError("country_code 须为两个英文字母，例如 CN。")

    # 地名服务用逗号接收地区限定；常见中文市名用去掉「市」的名称查询。
    place, separator, region = city.strip().replace("，", ",").partition(",")
    place = place.strip()
    if place.endswith("市") and len(place) > 2:
        place = place.removesuffix("市")
    if len(place) < 2:
        raise ToolError("请提供至少两个字符的城市名。")
    query = place + (f", {region.strip()}" if separator and region.strip() else "")
    params: dict[str, str | int | float] = {"name": query, "count": 1, "language": "zh"}
    if isinstance(country, str):
        params["countryCode"] = country.upper()
    locations = _get_json(GEOCODING_URL, params, context).get("results", [])
    if locations == []:
        raise ToolError("找不到该城市，请检查地名或补充省份、国家。")
    if not isinstance(locations, list) or not isinstance(locations[0], dict):
        raise ToolError("天气服务返回了无法识别的地点。")
    location = locations[0]
    latitude = _weather_number(location.get("latitude"))
    longitude = _weather_number(location.get("longitude"))
    if latitude is None or longitude is None or not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ToolError("天气服务返回的城市坐标无效。")

    forecast = _get_json(WEATHER_URL, {
        "latitude": latitude,
        "longitude": longitude,
        "current": ",".join(CURRENT_FIELDS),
        "timezone": "auto",
        "temperature_unit": "celsius",
        "wind_speed_unit": "kmh",
    }, context)
    current = forecast.get("current")
    if not isinstance(current, dict) or not isinstance(current.get("time"), str):
        raise ToolError("天气服务暂时没有这个地点的当前数据。")
    values = {field: _weather_number(current.get(field)) for field in CURRENT_FIELDS}
    if all(value is None for value in values.values()):
        raise ToolError("天气服务暂时没有这个地点的当前数据。")
    return json.dumps({
        "city": location.get("name") or place,
        "region": location.get("admin1"),
        "country": location.get("country"),
        "local_time": current["time"],
        "timezone": forecast.get("timezone"),
        "condition": WEATHER_CONDITIONS.get(values["weather_code"], "未知"),
        "temperature_c": values["temperature_2m"],
        "feels_like_c": values["apparent_temperature"],
        "humidity_percent": values["relative_humidity_2m"],
        "wind_speed_kmh": values["wind_speed_10m"],
        "source": "Open-Meteo",
        "source_url": "https://open-meteo.com/",
    }, ensure_ascii=False)


GET_WEATHER = Tool(
    name="get_weather",
    description="查询指定城市的当前天气，包括当地数据时间、天气状况、气温、体感温度、湿度和风速。"
                "回答时注明匹配到的地点和数据来源。",
    properties={
        "city": {"type": "string", "description": "城市名，例如北京或 Paris, France。"},
        "country_code": {"type": "string", "description": "可选的两位国家代码，例如 CN、FR。"},
    },
    optional_parameters=("country_code",),
    handler=_current_weather,
    external_output=True,
)
