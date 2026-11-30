"""验证天气工具的查询参数、返回字段和权限。"""

import io
import json
import unittest
from unittest.mock import patch
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit

from stepbot.config import TOOL_DEFAULTS, WEATHER_SETTING
from stepbot.model import ToolCall
from stepbot.tools import GET_WEATHER, ToolRegistry
from stepbot.tools.weather import GEOCODING_URL, MAX_RESPONSE_BYTES, REQUEST_TIMEOUT_SECONDS, WEATHER_URL


def _weather_call(**arguments: str) -> ToolCall:
    """构造用于测试的天气查询调用。"""
    return {
        "id": "weather-test",
        "type": "function",
        "function": {"name": GET_WEATHER.name, "arguments": json.dumps(arguments)},
    }


def _reply(payload: dict) -> io.BytesIO:
    """构造天气接口测试所需的响应。"""
    return io.BytesIO(json.dumps(payload).encode("utf-8"))


class WeatherTests(unittest.TestCase):
    def test_localized_city_and_metric_weather(self) -> None:
        """验证本地化城市名称与公制天气数据的处理。"""
        location = {
            "results": [{
                "name": "北京", "admin1": "北京市", "country": "中国",
                "latitude": 39.9, "longitude": 116.4,
            }],
        }
        forecast = {"timezone": "Asia/Shanghai", "current": {
            "time": "2026-11-28T14:00", "temperature_2m": 8.2, "apparent_temperature": 5.1,
            "relative_humidity_2m": 36, "wind_speed_10m": 10.4, "weather_code": 2,
        }}
        with patch("stepbot.tools.weather.urlopen", side_effect=[_reply(location), _reply(forecast)]) as request:
            result = ToolRegistry(GET_WEATHER).run(_weather_call(city=" 北京市 ", country_code="cn"))
        weather = json.loads(result["result"])
        self.assertEqual(weather["city"], "北京")
        self.assertEqual(weather["timezone"], "Asia/Shanghai")
        self.assertEqual(weather["local_time"], "2026-11-28T14:00")
        self.assertEqual(weather["temperature_c"], 8.2)
        self.assertEqual(weather["feels_like_c"], 5.1)
        self.assertEqual(weather["condition"], "局部多云")
        self.assertEqual(weather["humidity_percent"], 36)
        self.assertEqual(weather["wind_speed_kmh"], 10.4)
        self.assertEqual(weather["source"], "Open-Meteo")

        geocode, conditions = [entry.args[0] for entry in request.call_args_list]
        self.assertEqual(geocode.split("?")[0], GEOCODING_URL)
        self.assertEqual(conditions.split("?")[0], WEATHER_URL)
        self.assertEqual(parse_qs(urlsplit(geocode).query)["name"], ["北京"])
        self.assertEqual(parse_qs(urlsplit(geocode).query)["countryCode"], ["CN"])
        self.assertEqual(parse_qs(urlsplit(conditions).query)["latitude"], ["39.9"])
        self.assertEqual(parse_qs(urlsplit(conditions).query)["timezone"], ["auto"])
        self.assertTrue(all(entry.kwargs["timeout"] == REQUEST_TIMEOUT_SECONDS for entry in request.call_args_list))

    def test_bad_arguments_and_missing_location(self) -> None:
        """验证无效参数和找不到地点时的错误提示。"""
        registry = ToolRegistry(GET_WEATHER)
        with patch("stepbot.tools.weather.urlopen", return_value=_reply({})) as request:
            for arguments in ({"city": ""}, {"city": "巴黎", "country_code": "France"}):
                self.assertIn("error", registry.run(_weather_call(**arguments)))
            request.assert_not_called()
            self.assertIn("找不到该城市", registry.run(_weather_call(city="不存在的城市"))["error"])
            request.assert_called_once()

    def test_network_and_invalid_payload_errors(self) -> None:
        """验证网络异常和无效接口响应的处理。"""
        registry = ToolRegistry(GET_WEATHER)
        for failure, message in (
            (TimeoutError(), "超时"), (URLError("test-only"), "无法连接"),
            (io.BytesIO(b"invalid json"), "无法识别"),
            (io.BytesIO(b"x" * (MAX_RESPONSE_BYTES + 1)), "数据过大"),
        ):
            with self.subTest(message=message), patch("stepbot.tools.weather.urlopen", side_effect=[failure]):
                self.assertIn(message, registry.run(_weather_call(city="上海"))["error"])

    def test_config_controls_visibility_and_requires_approval(self) -> None:
        """验证配置控制天气工具是否可见及是否需要审批。"""
        with patch("stepbot.tools.weather.urlopen") as request:
            for permission, state in (("deny", "已停用"), ("ask", "执行前确认"), ("allow", "已启用")):
                with self.subTest(permission=permission), patch(
                    "stepbot.tools.setup.read_settings", return_value=TOOL_DEFAULTS | {WEATHER_SETTING: permission}
                ):
                    registry = ToolRegistry.from_env()
                    self.assertRegex(registry.status(240), rf"(?m)^{state} +│ .*天气查询")
                    self.assertEqual(
                        [item["function"]["name"] for item in registry.definitions()],
                        [] if permission == "deny" else [GET_WEATHER.name],
                    )
                    if permission == "ask":
                        result = registry.run(_weather_call(city="北京"), approve_tool=lambda _: False)
                        self.assertIn("用户已拒绝", result["error"])
            request.assert_not_called()
