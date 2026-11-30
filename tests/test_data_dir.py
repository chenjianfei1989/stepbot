"""验证外部目录中的配置和日志在新进程中仍可读取。"""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


class DataDirectoryTests(unittest.TestCase):
    def test_config_and_logs_are_shared_across_processes(self) -> None:
        """验证两个进程能从同一外部目录读到配置、诊断日志和扩展日志。"""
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
from stepbot.extensions.events import ExtensionEvent
from stepbot.extensions.loader import load_extensions
from stepbot.extensions.services import run_services
from stepbot.logs.model_request_log import log_model_request
from stepbot.logs.runtime_log import log_task_change
from stepbot.paths import PROJECT_ROOT
_save_settings(None, {"STEPBOT_TEST_DATA_DIR": "跨进程保留"})
log_model_request({"messages": []})
log_task_change("task_submitted", 123)
extensions = load_extensions(PROJECT_ROOT, "heartbeat,event_logger")
with run_services(extensions.services):
    for _, record in extensions.subscriptions:
        record(ExtensionEvent("turn_started", "test-session"))
"""],
                cwd=work_dir, env=env, capture_output=True, check=True, timeout=10,
            )
            restored = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", "-c", """
import json
from stepbot.config import read_settings
from stepbot.logs.runtime_log import read_events
from stepbot.paths import LOG_DIR
print(json.dumps({
    "value": read_settings({"STEPBOT_TEST_DATA_DIR": ""})["STEPBOT_TEST_DATA_DIR"],
    "events": read_events("T123"),
    "log_files": sorted(path.name for path in LOG_DIR.glob("*.jsonl")),
}))
"""],
                cwd=work_dir, env=env, capture_output=True, check=True, timeout=10,
            )
            records = json.loads(restored.stdout)
            self.assertEqual(records["value"], "跨进程保留")
            self.assertEqual([event["event"] for event in records["events"]], ["task_submitted"])
            self.assertEqual(records["log_files"], [
                "extension-events.jsonl", "extension-heartbeat.jsonl", "model-requests.jsonl", "runtime.jsonl",
            ])
            self.assertFalse((work_dir / ".env").exists())
