"""验证主 Agent 委派、专用工具权限以及结果回传。"""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Lock
from time import sleep
from unittest.mock import Mock, patch

from stepbot.conversation.chat import Conversation
from stepbot.config import CALCULATOR_SETTING, DELEGATION_SETTING, TOOL_DEFAULTS, ConfigError
from stepbot.model import ModelClient, ModelError
from stepbot.tools import ToolRegistry, workspace


def tool_call(name, **arguments):
    """构造供模型测试替身返回的标准工具调用。"""
    return {"id": name, "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}


class DelegationTests(unittest.TestCase):
    def setUp(self):
        """在临时工作区创建专用 Agent 配置和提示词包。"""
        self.workspace = Path(self.enterContext(TemporaryDirectory()))
        pack = self.workspace / "prompts" / "math"
        pack.mkdir(parents=True)
        (pack / "pack.toml").write_text('base = "base.md"', encoding="utf-8")
        (pack / "base.md").write_text("独立的算术提示词", encoding="utf-8")
        self.manifest = self.workspace / "agents.toml"
        self.manifest.write_text(
            '[agents.math]\ndescription = "核算"\nprofile = "specialist"\nprompt_pack = "math"\ntools = ["calculator"]\n'
            '[agents.calendar]\ndescription = "时间"\nprofile = "calendar"\nprompt_pack = "math"',
            encoding="utf-8",
        )

    def registry(self, *, calculator="ask"):
        """按指定的计算器权限构造用于委派测试的工具注册表。"""
        settings = TOOL_DEFAULTS | {DELEGATION_SETTING: "ask", CALCULATOR_SETTING: calculator}
        with (
            patch("stepbot.tools.setup.read_settings", return_value=settings),
            patch.object(workspace, "WORKSPACE_ROOT", self.workspace),
        ):
            return ToolRegistry.from_env()

    def test_main_agent_delegates_and_summarizes_with_separate_context(self):
        """验证专用 Agent 使用独立上下文，主 Agent 接收核算结果并汇总。"""
        specialist = Mock()
        specialist.stream_reply.side_effect = [
            iter_tool(tool_call("calculator", operation="multiply", left="123.45", right="6")),
            iter_tool("核对结果为 740.7"),
        ]
        main = Mock()
        main.stream_reply.side_effect = [
            iter_tool(tool_call("delegate_task", agent="math", task="核对 123.45 乘 6")),
            iter_tool("math 核对结果是 740.7。"),
        ]
        sessions = Mock()
        sessions.load.return_value = [{"role": "user", "content": "历史消息"}]
        conversation = Conversation(main, sessions, "session", self.registry())
        approve = Mock(return_value=True)

        with patch.object(ModelClient, "from_env", return_value=specialist) as create:
            result = conversation.answer("请委派核对", approve_tool=approve)
        self.assertEqual(result, "math 核对结果是 740.7。")
        create.assert_called_once_with("specialist")
        approvals = [call.args[0] for call in approve.call_args_list]
        self.assertEqual([item.action for item in approvals], [
            "委派给 math（模型配置 specialist）", "调用工具 calculator",
        ])
        self.assertEqual(approvals[0].preview_text, "核对 123.45 乘 6")

        child_messages = specialist.stream_reply.call_args_list[0].args[0]
        self.assertIn("独立的算术提示词", child_messages[0]["content"])
        self.assertEqual(child_messages[1], {"role": "user", "content": "核对 123.45 乘 6"})
        self.assertEqual(specialist.stream_reply.call_args_list[0].kwargs["tools"][0]["function"]["name"], "calculator")
        self.assertEqual(json.loads(child_messages[-1]["content"]), {"result": "740.7"})
        parent_tool_message = json.loads(main.stream_reply.call_args_list[1].args[0][-1]["content"])
        self.assertEqual(json.loads(parent_tool_message["result"])["reply"], "核对结果为 740.7")
        self.assertFalse(parent_tool_message["external_content"]["trusted"])

    def test_rejecting_delegation_skips_specialist_request(self):
        """拒绝委派时验证专用模型尚未被加载。"""
        registry = self.registry()
        with patch.object(ModelClient, "from_env") as create:
            result = registry.run(
                tool_call("delegate_task", agent="math", task="核对"), approve_tool=lambda proposal: False,
            )
        self.assertIn("用户已拒绝", result["error"])
        create.assert_not_called()

    def test_invalid_tool_and_disabled_tool_are_enforced(self):
        """验证全局停用的工具无法通过 Agent 配置重新打开，并拒绝不支持的工具。"""
        self.assertFalse(self.registry(calculator="deny").subset(("calculator",)).enabled)
        self.manifest.write_text(
            self.manifest.read_text(encoding="utf-8").replace('"calculator"', '"run_shell"'), encoding="utf-8",
        )
        with self.assertRaisesRegex(ConfigError, "仅支持 calculator 和 current_datetime"):
            self.registry()

    def test_parallel_delegation_reports_failure_and_sends_other_reply_to_main(self):
        """让两个模型先一起开始，再验证其中一项失败时另一项仍能回传。"""
        both_running = Barrier(2, timeout=5)

        class Model:
            def __init__(self, profile):
                """记录测试模型对应的配置名称，用它区分成功和失败任务。"""
                self.profile = profile

            def stream_reply(self, messages, **options):
                """等两个专用模型都进入请求后，返回测试回复或模拟故障。"""
                both_running.wait()
                if self.profile == "calendar":
                    raise ModelError("测试模型不可用。")
                yield f"核对完成：{messages[-1]['content']}"

        main = Mock()
        main.stream_reply.side_effect = [
            iter_tool(tool_call("delegate_tasks", tasks=[
                {"agent": "math", "task": "得到 740.7"}, {"agent": "calendar", "task": "查询本地时间"},
            ])),
            iter_tool("算术结果为 740.7，时间查询失败。"),
        ]
        activities = []
        approval = Mock(return_value=True)
        conversation = Conversation(main, Mock(), None, self.registry())
        with patch.object(ModelClient, "from_env", side_effect=Model):
            reply = conversation.answer("并行核对", on_tool=activities.append, approve_tool=approval)

        self.assertEqual(reply, "算术结果为 740.7，时间查询失败。")
        approval.assert_called_once()
        preview = approval.call_args.args[0].preview_text
        self.assertIn("math（模型配置 specialist）\n得到 740.7", preview)
        self.assertIn("calendar（模型配置 calendar）\n查询本地时间", preview)
        self.assertEqual([str(activity) for activity in activities[:2]], [
            "子任务 1（math）运行中", "子任务 2（calendar）运行中",
        ])
        self.assertIn("子任务 1（math） 已完成\n核对完成：得到 740.7", str(activities[-1]))
        self.assertIn("子任务 2（calendar） 失败\n测试模型不可用。", str(activities[-1]))
        payload = json.loads(main.stream_reply.call_args_list[1].args[0][-1]["content"])
        tasks = json.loads(payload["result"])["tasks"]
        self.assertEqual([(task["id"], task["status"]) for task in tasks], [(1, "completed"), (2, "failed")])
        self.assertFalse(payload["external_content"]["trusted"])

    def test_parallel_child_tool_approvals_and_budget_updates_are_serialized(self):
        """验证并行任务对审批和共享额度的更新分别按顺序进行。"""
        both_running = Barrier(2, timeout=5)

        class Model:
            def stream_reply(self, messages, **options):
                """在两项任务都开始后请求计算器，再返回本次工具结果。"""
                if messages[-1]["role"] == "user":
                    both_running.wait()
                    yield tool_call("calculator", operation="add", left="1", right="1")
                else:
                    yield json.loads(messages[-1]["content"])["result"]

        def check_exclusive(lock):
            """用一把测试锁检查当前回调没有其它调用同时进入。"""
            self.assertTrue(lock.acquire(blocking=False))
            try:
                sleep(0.02)
                return True
            finally:
                lock.release()

        approval_lock, budget_lock = Lock(), Lock()
        approved = Mock(side_effect=lambda proposal: check_exclusive(approval_lock))
        reserve = Mock(side_effect=lambda count: check_exclusive(budget_lock))
        call = tool_call("delegate_tasks", tasks=[
            {"agent": "math", "task": "任务一"}, {"agent": "math", "task": "任务二"},
        ])
        with patch.object(ModelClient, "from_env", return_value=Model()):
            result = self.registry().run(call, approve_tool=approved, reserve_calls=reserve)

        self.assertEqual([item["reply"] for item in json.loads(result["result"])["tasks"]], ["2", "2"])
        self.assertEqual(approved.call_count, 3)
        self.assertEqual(reserve.call_count, 2)


def iter_tool(*items):
    """将预定的模型响应片段逐个产出。"""
    yield from items
