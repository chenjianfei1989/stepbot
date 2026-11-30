"""验证 Shell 测试工具的权限、审批和真实执行结果。"""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from stepbot.config import SHELL_SETTING, TOOL_DEFAULTS
from stepbot.processes.execution import ExecutionResult
from stepbot.tools import RUN_SHELL, ToolProposal, ToolRegistry


def call_shell(**arguments: str) -> dict:
    return {
        "id": "shell-test",
        "type": "function",
        "function": {"name": RUN_SHELL.name, "arguments": json.dumps(arguments)},
    }


class ShellToolTests(unittest.TestCase):
    command = "python -m unittest discover -s tests"

    def setUp(self) -> None:
        temporary = self.enterContext(TemporaryDirectory())
        self.workspace = Path(temporary).resolve()
        self.enterContext(patch("stepbot.tools.workspace.WORKSPACE_ROOT", self.workspace))

    def registry(self, permission: str) -> ToolRegistry:
        with patch("stepbot.tools.setup.read_settings", return_value=TOOL_DEFAULTS | {SHELL_SETTING: permission}):
            return ToolRegistry.from_env()

    def test_disabled_or_unapproved_tool_does_not_start_process(self) -> None:
        call = call_shell(command=self.command)
        with patch("stepbot.tools.execution_tools.run_process") as run:
            disabled = self.registry("deny")
            self.assertEqual(disabled.definitions(), [])
            self.assertIn("error", disabled.run(call, approve_tool=lambda _: True))

            for permission in ("allow", "ask"):
                with self.subTest(permission=permission):
                    enabled = self.registry(permission)
                    self.assertRegex(enabled.status(240), r"(?m)^执行前确认 +│ .*Shell 测试")
                    self.assertIn("error", enabled.run(call))
                    self.assertIn("用户已拒绝", enabled.run(call, approve_tool=lambda _: False)["error"])
            run.assert_not_called()

    def test_unsupported_command_or_directory_is_rejected_before_preview(self) -> None:
        registry = self.registry("ask")
        with patch("stepbot.tools.execution_tools.run_process") as run:
            for call in (call_shell(command=self.command + " & echo unexpected"),
                         call_shell(command=self.command, directory=".."),
                         call_shell(command=self.command, directory="missing")):
                with self.subTest(call=call):
                    self.assertIn("error", registry.run(call, approve_tool=lambda _: self.fail("unexpected preview")))
            run.assert_not_called()

    def test_approved_unittest_runs_in_the_previewed_directory(self) -> None:
        project = self.workspace / "project with spaces"
        tests = project / "tests"
        tests.mkdir(parents=True)
        (tests / "test_example.py").write_text(
            'import unittest\n\nclass Example(unittest.TestCase):\n'
            '    def test_example(self):\n        print("example-output")\n',
            encoding="utf-8",
        )
        previews: list[ToolProposal] = []

        def approve(proposal: ToolProposal) -> bool:
            previews.append(proposal)
            return True

        result = self.registry("ask").run(
            call_shell(command=self.command, directory=project.name), approve_tool=approve
        )
        self.assertEqual(len(previews), 1)
        self.assertIn(project.name, previews[0].preview())
        self.assertIn(self.command, previews[0].preview())
        self.assertIn("退出码：0", result["result"])
        self.assertIn("example-output", result["result"])

    def test_terminal_control_codes_are_escaped_and_limits_are_visible(self) -> None:
        outcome = ExecutionResult(1, b"\x1b[31mtest\r\n", timed_out=True, output_truncated=True)
        with patch("stepbot.tools.execution_tools.run_process", return_value=outcome):
            result = self.registry("ask").run(call_shell(command=self.command), approve_tool=lambda _: True)
        display = result["result"]
        self.assertIn("退出码：1", display)
        self.assertIn("运行超过", display)
        self.assertIn("输出超过", display)
        self.assertNotIn("\x1b", display)
