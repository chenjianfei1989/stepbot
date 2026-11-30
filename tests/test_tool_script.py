"""验证脚本结果引用、子调用权限和对话调用额度。"""

import json
import unittest
from unittest.mock import patch

from stepbot.conversation.chat import Conversation
from stepbot.config import CALCULATOR_SETTING, PYTHON_SETTING, TOOL_DEFAULTS, TOOL_SCRIPT_SETTING
from stepbot.model import ToolCall
from stepbot.tools import RUN_SCRIPT_NAME, ToolRegistry


def tool_call(name: str, arguments: dict, call_id: str = "test") -> ToolCall:
    """构造测试用的组合工具调用。"""
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}


def calculation(left: object, right: str, operation: str = "add") -> dict:
    """构造组合脚本中的计算器步骤。"""
    return {"operation": operation, "left": left, "right": right}


class ToolScriptTests(unittest.TestCase):
    def setUp(self) -> None:
        """准备组合工具测试所需的输入数据。"""
        self.arguments = {
            "steps": [
                {"id": "product", "tool": "calculator", "arguments": calculation("16", "9", "multiply")},
                {"id": "total", "tool": "calculator", "arguments": calculation({"from": "product"}, "5")},
            ],
            "outputs": ["total"],
        }
        self.call = tool_call(RUN_SCRIPT_NAME, self.arguments)

    def registry(self, calculator: str = "allow", script: str = "allow") -> ToolRegistry:
        """构建供测试使用的工具注册表。"""
        settings = TOOL_DEFAULTS | {
            CALCULATOR_SETTING: calculator, TOOL_SCRIPT_SETTING: script, PYTHON_SETTING: "allow",
        }
        with patch("stepbot.tools.setup.read_settings", return_value=settings):
            return ToolRegistry.from_env()

    def test_chains_results_and_returns_outputs_only(self) -> None:
        """验证步骤之间能传递结果且只返回指定输出。"""
        result = self.registry().run(self.call)
        self.assertEqual(json.loads(result["result"]), {"outputs": {"total": "149"}})

    def test_child_permissions_and_script_permission_are_enforced(self) -> None:
        """验证组合工具及其子工具都要通过权限检查。"""
        self.assertIn("error", self.registry(script="deny").run(self.call))
        self.assertIn("未启用", self.registry(calculator="deny").run(self.call)["error"])
        self.assertIn("需要在", self.registry(script="ask").run(self.call)["error"])
        previews = []

        def approve(proposal):
            """记录审批请求并按测试设定返回结果。"""
            previews.append(proposal.action)
            return True

        result = self.registry(calculator="ask", script="ask").run(self.call, approve_tool=approve)
        self.assertIn("result", result)
        self.assertEqual(previews, [f"调用工具 {RUN_SCRIPT_NAME}", "调用工具 calculator", "调用工具 calculator"])
        result = self.registry(calculator="ask").run(self.call, approve_tool=lambda _: False)
        self.assertIn("步骤 product 失败", result["error"])

    def test_invalid_script_is_rejected_before_running_any_step(self) -> None:
        """验证无效脚本会在执行任何步骤前被拒绝。"""
        registry = self.registry(calculator="ask")
        for bad_step in (
            {"id": "later", "tool": "run_python", "arguments": {"code": "print('test')"}},
            {"id": "later", "tool": RUN_SCRIPT_NAME, "arguments": {}},
            {"id": "later", "tool": "calculator", "arguments": calculation({"from": "later"}, "1")},
        ):
            with self.subTest(tool=bad_step["tool"]):
                arguments = self.arguments | {"steps": [*self.arguments["steps"], bad_step]}
                result = registry.run(
                    tool_call(RUN_SCRIPT_NAME, arguments),
                    approve_tool=lambda _: self.fail("invalid script ran a step"),
                )
                self.assertIn("error", result)

    def test_insufficient_budget_rejects_script_before_first_step(self) -> None:
        """验证调用额度不足时脚本从第一步起就不会执行。"""
        def reserve_calls(count: int) -> bool:
            """模拟调用额度不足，拒绝预留所需次数。"""
            self.assertEqual(count, 2)
            return False

        result = self.registry(calculator="ask").run(
            self.call, reserve_calls=reserve_calls, approve_tool=lambda _: self.fail("budget was insufficient")
        )
        self.assertIn("剩余工具调用次数不足", result["error"])

    def test_unparseable_numeric_argument_returns_tool_error(self) -> None:
        """验证无法解析的数值参数会返回工具错误。"""
        oversized_number = "1" * 5000
        call = tool_call(RUN_SCRIPT_NAME, {})
        call["function"]["arguments"] = '{"number": ' + oversized_number + "}"
        with patch("stepbot.tools.registry.json.loads", side_effect=ValueError("integer too long")):
            self.assertIn("JSON", self.registry().run(call)["error"])

    def test_conversation_counts_script_steps_against_turn_limit(self) -> None:
        """验证组合脚本中的步骤计入本轮工具调用次数。"""
        requests = [
            self.call,
            tool_call("calculator", calculation("1", "1"), "extra-one"),
            tool_call("calculator", calculation("2", "3"), "extra-two"),
        ]
        allowed = []
        activities = []

        class Model:
            def stream_reply(self, messages, *, allow_tools, **options):
                """模拟模型发起组合工具调用并接收结果。"""
                allowed.append(allow_tools)
                if requests:
                    yield requests.pop(0)
                else:
                    yield "完成"

        class Sessions:
            def create(self):
                """用固定会话编号替代真实会话创建。"""
                return "script-test"

            def append_turn(self, *args):
                """提供测试用的会话历史写入方法。"""
                pass

        conversation = Conversation(Model(), Sessions(), None, self.registry())
        reply = conversation.answer("执行两步脚本，再计算两次", on_tool=activities.append)
        self.assertEqual(reply, "完成")
        self.assertEqual(allowed, [True, True, True, False])
        self.assertEqual([item.name for item in activities], [RUN_SCRIPT_NAME, "calculator", "calculator"])
