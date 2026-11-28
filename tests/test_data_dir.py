"""验证外部目录中的配置和日志在新进程中仍可读取。"""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


class DataDirectoryTests(unittest.TestCase):
    def test_config_and_both_logs_are_shared_across_processes(self) -> None:
        project = Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as directory:
            data_dir = Path(directory) / "persistent"
            work_dir = Path(directory) / "separate-workspace"
            work_dir.mkdir()
            env = os.environ | {"STEPBOT_DATA_DIR": str(data_dir), "PYTHONPATH": str(project)}
            env.pop("STEPBOT_TEST_DATA_DIR", None)
            subprocess.run(
                [sys.executable, "-B", "-X", "utf8", "-c", """
from stepbot.config import _save_settings
from stepbot.model_request_log import log_model_request
from stepbot.runtime_log import log_task_change
_save_settings(None, {"STEPBOT_TEST_DATA_DIR": "跨进程保留"})
log_model_request({"messages": []})
log_task_change("task_submitted", 123)
"""],
                cwd=work_dir, env=env, capture_output=True, check=True, timeout=10,
            )
            restored = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", "-c", """
import json
from stepbot.config import read_settings
from stepbot.runtime_log import read_events
print(json.dumps({
    "value": read_settings({"STEPBOT_TEST_DATA_DIR": ""})["STEPBOT_TEST_DATA_DIR"],
    "events": read_events("T123"),
}))
"""],
                cwd=work_dir, env=env, capture_output=True, check=True, timeout=10,
            )
            records = json.loads(restored.stdout)
            self.assertEqual(records["value"], "跨进程保留")
            self.assertEqual([event["event"] for event in records["events"]], ["task_submitted"])
            self.assertTrue((data_dir / ".stepbot-logs" / "model-requests.jsonl").is_file())
            self.assertFalse((work_dir / ".env").exists())
