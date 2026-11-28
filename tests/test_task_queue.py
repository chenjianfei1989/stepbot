"""验证后台问答与终端对话并行，以及任务状态和结果的持久化。"""

import sqlite3
import unittest
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
from unittest.mock import Mock

from stepbot.chat import Conversation
from stepbot.model import ModelError
from stepbot.session import SessionError
from stepbot.tasks.store import TaskStore
from stepbot.tasks.worker import TaskQueue
from stepbot.tools import ToolRegistry


class TaskQueueTests(unittest.TestCase):
    def setUp(self) -> None:
        self.workspace = Path(self.enterContext(TemporaryDirectory()))
        self.database = self.workspace / "tasks.sqlite"
        self.store = TaskStore(self.open_cursor, self.workspace)

    @contextmanager
    def open_cursor(self):
        """用 SQLite 文件保存测试任务，仍执行实际查询和状态更新条件。"""
        with closing(sqlite3.connect(self.database, isolation_level=None)) as connection:
            with closing(connection.cursor()) as cursor:
                def execute(sql, parameters=()):
                    if sql.lstrip().startswith("CREATE TABLE"):
                        sql = (
                            "CREATE TABLE IF NOT EXISTS stepbot_background_tasks ("
                            "id INTEGER PRIMARY KEY AUTOINCREMENT, workspace_key BLOB, profile TEXT, "
                            "state TEXT DEFAULT 'queued', receiving INTEGER DEFAULT 0, prompt TEXT, outcome TEXT)"
                        )
                    return cursor.execute(sql.replace("%s", "?"), parameters)

                yield CursorAdapter(cursor, execute)

    def test_background_reply_leaves_foreground_conversation_available(self) -> None:
        release_reply = Event()

        class Model:
            def stream_reply(self, messages, **options):
                if messages[-1]["content"] == "后台问题":
                    yield "后台"
                    if not release_reply.wait(5):
                        raise ModelError("等待测试信号超时。")
                    yield "答案"
                else:
                    yield "前台答案"

        model = Model()
        queue = TaskQueue(self.store, model, "DEFAULT")
        conversation = Conversation(model, Mock(), None, ToolRegistry(), task_queue=queue)

        def command(text):
            return conversation.local_data_command(text)()

        with queue.running():
            try:
                self.assertIn("已提交后台任务 T1", command("/tasks submit 后台问题"))
                deadline = monotonic() + 5
                while not self.store.get(1).receiving and monotonic() < deadline:
                    sleep(0.01)
                self.assertIn("正在接收模型回复", command("/tasks show T1"))
                self.assertEqual(conversation.answer("前台问题"), "前台答案")
                self.assertEqual(conversation.history[-1]["content"], "前台答案")
                self.assertIn("T1 运行中", command("/tasks list"))
            finally:
                release_reply.set()

        reopened = TaskStore(self.open_cursor, self.workspace)
        self.assertEqual((reopened.get(1).state, reopened.get(1).outcome), ("completed", "后台答案"))
        self.assertIn("回复：\n后台答案", command("/tasks show T1"))
        self.assertIsNone(reopened.claim("default"))

    def test_only_matching_workspace_and_profile_can_claim_and_save_failure(self) -> None:
        identifier = self.store.add("work", "独立问题")
        other_workspace = TaskStore(self.open_cursor, self.workspace / "other")
        self.assertIsNone(other_workspace.claim("work"))
        self.assertIsNone(self.store.claim("default"))

        model = Mock()
        model.stream_reply.side_effect = ModelError("测试模型失败。")
        reopened = TaskStore(self.open_cursor, self.workspace)
        with TaskQueue(reopened, model, "work").running():
            deadline = monotonic() + 5
            while reopened.get(identifier).state != "failed" and monotonic() < deadline:
                sleep(0.01)
            self.assertEqual(reopened.get(identifier).outcome, "测试模型失败。")
        model.stream_reply.assert_called_once_with([{"role": "user", "content": "独立问题"}])
        with self.assertRaises(SessionError):
            other_workspace.get(identifier)


class CursorAdapter:
    def __init__(self, cursor, execute):
        self._cursor = cursor
        self.execute = execute

    def __iter__(self):
        return iter(self._cursor)

    def __getattr__(self, name):
        return getattr(self._cursor, name)
