"""验证 Python 工具的权限、代码预览及生成文件。"""

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from stepbot.config import PYTHON_SETTING, TOOL_DEFAULTS
from stepbot.model import ToolCall
from stepbot.tools import MAX_PYTHON_CODE_BYTES, PYTHON_RUNS_DIR, ToolProposal, ToolRegistry


def tool_call(name: str, **arguments: str) -> ToolCall:
    return {
        "id": "python-test",
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments)},
    }


class PythonToolTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = self.enterContext(TemporaryDirectory())
        self.workspace = Path(temporary).resolve()
        self.enterContext(patch("stepbot.tools.workspace.WORKSPACE_ROOT", self.workspace))
        self.runs = self.workspace / PYTHON_RUNS_DIR

    def registry(self, permission: str) -> ToolRegistry:
        with patch("stepbot.tools.registry.read_settings", return_value=TOOL_DEFAULTS | {PYTHON_SETTING: permission}):
            return ToolRegistry.from_env()

    def test_environment_info_contains_only_public_fields(self) -> None:
        call = tool_call("python_info")
        self.assertIn("error", self.registry("deny").run(call))
        self.assertIn("error", self.registry("ask").run(call))
        info = json.loads(self.registry("allow").run(call)["result"])
        self.assertEqual(info["python_version"], sys.version.split()[0])
        self.assertEqual(info["output_root"], PYTHON_RUNS_DIR)
        self.assertEqual(set(info), {
            "python_version", "platform", "timeout_seconds", "max_output_bytes", "max_code_bytes", "output_root",
        })

    def test_code_requires_approval_and_valid_preview(self) -> None:
        call = tool_call("run_python", code="print('test')")
        self.assertEqual(self.registry("deny").definitions(), [])
        for permission in ("allow", "ask"):
            registry = self.registry(permission)
            self.assertIn("error", registry.run(call))
            self.assertIn("用户已拒绝", registry.run(call, approve_tool=lambda _: False)["error"])
        for code in ("", "print('\x1b')", "#" * (MAX_PYTHON_CODE_BYTES + 1)):
            with self.subTest(code_length=len(code)):
                outcome = self.registry("allow").run(
                    tool_call("run_python", code=code), approve_tool=lambda _: self.fail("unexpected preview")
                )
                self.assertIn("error", outcome)
        self.assertFalse(self.runs.exists())

    def test_prints_output_and_preserves_files_in_each_run(self) -> None:
        code = (
            "from pathlib import Path\n"
            "Path('hello.txt').write_text('你好', encoding='utf-8')\n"
            "print('写入成功')"
        )
        registry = self.registry("ask")
        previews: list[ToolProposal] = []

        def approve(proposal: ToolProposal) -> bool:
            self.assertIn(code, proposal.preview())
            previews.append(proposal)
            return True

        for _ in range(2):
            result = registry.run(tool_call("run_python", code=code), approve_tool=approve)["result"]
            self.assertIn("退出码：0", result)
            self.assertIn("写入成功", result)
            self.assertIn("hello.txt", result)
        files = sorted(self.runs.glob("*/hello.txt"))
        self.assertEqual(len(files), 2)
        self.assertEqual(len(previews), 2)
        for file in files:
            self.assertEqual(file.read_text(encoding="utf-8"), "你好")
            self.assertTrue(any(file.parent.as_posix() in p.preview() for p in previews))

    def test_script_failure_reports_exit_code_and_partial_output(self) -> None:
        code = "print('before error')\nraise SystemExit(3)"
        result = self.registry("allow").run(tool_call("run_python", code=code), approve_tool=lambda _: True)
        self.assertIn("退出码：3", result["result"])
        self.assertIn("before error", result["result"])
