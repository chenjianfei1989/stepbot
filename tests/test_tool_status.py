"""验证工具状态分组、终端换行和单次问答输出。"""

import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest.mock import Mock

from stepbot.cli.terminal import run_once
from stepbot.conversation.chat import Conversation
from stepbot.tools import CALCULATOR, DELETE_FILE, FILE_INFO, MOVE_FILE, WRITE_TEXT, ToolRegistry
from stepbot.tools.status import format_status_table


class ToolStatusTests(unittest.TestCase):
    def test_groups_direct_tools_and_tools_requiring_confirmation(self) -> None:
        """验证直接执行和需要确认的工具按状态分组。"""
        registry = ToolRegistry(CALCULATOR, FILE_INFO, MOVE_FILE, DELETE_FILE, WRITE_TEXT)
        table = registry.status(240)
        self.assertRegex(table, r"(?m)^已启用 +│ 计算器、文件管理（查询）$")
        self.assertRegex(table, r"(?m)^执行前确认 +│ 文本写入、移动文件、删除文件$")
        self.assertRegex(table, r"(?m)^已停用 +│ .*天气查询")

    def test_narrow_table_wraps_names_and_keeps_columns_aligned(self) -> None:
        """验证窄终端下长工具名换行后各列仍然对齐。"""
        groups = {"已启用": ["计算器", "日期时间", "天气查询"], "执行前确认": [], "已停用": []}
        heading, divider, enabled, continuation, confirm, disabled = format_status_table(groups, 34).splitlines()
        self.assertTrue(heading.endswith("│ 功能"))
        self.assertIn("┼", divider)
        self.assertTrue(enabled.endswith("│ 计算器、日期时间"))
        self.assertEqual(continuation, " " * 11 + "│ 天气查询")
        self.assertTrue(confirm.endswith("│ 无"))
        self.assertTrue(disabled.endswith("│ 无"))

    def test_once_writes_status_table_to_stderr(self) -> None:
        """验证单次问答模式把工具状态表写到标准错误。"""
        class Model:
            def stream_reply(self, messages, **options):
                """模拟单次问答时模型返回的内容。"""
                yield "回答只写到标准输出"

        conversation = Conversation(Model(), Mock(), None, ToolRegistry(CALCULATOR))
        with redirect_stdout(StringIO()) as output, redirect_stderr(StringIO()) as status:
            self.assertEqual(run_once(conversation, "测试问题", tools_enabled=True), 0)
        self.assertEqual(output.getvalue(), "回答只写到标准输出\n")
        self.assertRegex(status.getvalue(), r"(?m)^已启用 +│ 计算器$")
