"""使用本地 Python 进程验证执行限制和进程回收。"""

import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from unittest.mock import patch

from stepbot.processes.execution import ExecutionError, ExecutionResult, run_process


class ExecutionTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = self.enterContext(TemporaryDirectory(prefix="StepBot execution "))
        self.workspace = Path(temporary).resolve()

    def run_python(self, code: str, *args: str, **limits) -> ExecutionResult:
        return run_process(
            [sys.executable, "-I", "-X", "utf8", "-u", "-c", code, *args],
            workspace=self.workspace, **limits,
        )

    def test_workspace_environment_and_arguments(self) -> None:
        directory = self.workspace / "sample"
        directory.mkdir()
        source = """
import os
import sys
print(os.getcwd())
print(os.getenv("STEPBOT_API_KEY"))
print(os.getenv("PYTHONPATH"))
print(sys.stdin.read() == "")
print(sys.argv[1])
print("stderr", file=sys.stderr)
sys.exit(7)
"""
        argument = 'literal & echo "test" | rest'
        with patch.dict(os.environ, {"STEPBOT_API_KEY": "test-only", "PYTHONPATH": "test-only"}):
            result = self.run_python(source, argument, cwd=Path("sample"))
        self.assertEqual(result.returncode, 7)
        self.assertEqual(
            result.output.decode().splitlines(), [str(directory), "None", "None", "True", argument, "stderr"]
        )
        self.assertFalse(result.timed_out)
        self.assertFalse(result.output_truncated)

    def test_rejects_invalid_working_directory(self) -> None:
        for directory in (Path(".."), self.workspace, Path("missing")):
            with self.subTest(directory=directory), self.assertRaises(ExecutionError):
                self.run_python("pass", cwd=directory)

    def test_output_cap_uses_bytes_and_marks_overflow(self) -> None:
        exact = self.run_python("import os; os.write(1, b'x' * 1024)", max_output_bytes=1024)
        self.assertEqual(exact.output, b"x" * 1024)
        self.assertFalse(exact.output_truncated)
        excess = self.run_python("import os; os.write(1, b'x' * 1_000_000)", max_output_bytes=1024)
        self.assertEqual(excess.output, b"x" * 1024)
        self.assertTrue(excess.output_truncated)

    def test_reaps_descendants_after_exit_and_timeout(self) -> None:
        child = """
import sys
import time
from pathlib import Path
Path(sys.argv[1]).touch()
time.sleep(3)
Path(sys.argv[2]).touch()
"""
        parent = """
import subprocess
import sys
import time
from pathlib import Path
subprocess.Popen([sys.executable, "-I", "-c", sys.argv[1], *sys.argv[2:4]])
while not Path(sys.argv[2]).exists():
    time.sleep(0.01)
print("started")
time.sleep(float(sys.argv[4]))
"""
        for timed_out in (False, True):
            with self.subTest(timed_out=timed_out):
                ready = self.workspace / f"ready-{timed_out}"
                witness = self.workspace / f"survived-{timed_out}"
                result = self.run_python(
                    parent, child, str(ready), str(witness), "10" if timed_out else "0",
                    timeout_seconds=1.5 if timed_out else 5.0,
                )
                self.assertTrue(ready.exists(), result)
                self.assertIn(b"started", result.output)
                self.assertEqual(result.timed_out, timed_out)
                if not timed_out:
                    self.assertEqual(result.returncode, 0)
        # 如果遗漏了派生进程，它会在等待后创建这个文件。
        sleep(3)
        self.assertEqual(list(self.workspace.glob("survived-*")), [])

    def test_cancellation_reaches_running_process(self) -> None:
        class Cancelled(Exception):
            pass

        ready = self.workspace / "running"
        source = """
import sys
import time
from pathlib import Path
Path(sys.argv[1]).touch()
time.sleep(10)
"""

        def check_cancelled() -> None:
            if ready.exists():
                raise Cancelled

        with self.assertRaises(Cancelled):
            self.run_python(source, str(ready), check_cancelled=check_cancelled, timeout_seconds=3)
