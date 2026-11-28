"""验证显式保存、跨会话读取和模型上下文中的长期偏好。"""

import json
import sqlite3
import unittest
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from stepbot.chat import Conversation
from stepbot.memory import MAX_CONTEXT_MEMORIES, MAX_MEMORY_LENGTH, MemoryStore, parse_remember_command
from stepbot.session import SessionError
from stepbot.tool_safety import EXTERNAL_CONTENT_GUIDANCE
from stepbot.tools import ToolRegistry


class MemoryTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = self.enterContext(TemporaryDirectory())
        self.database = Path(temporary) / "memories.sqlite"

    @contextmanager
    def open_cursor(self):
        """用临时数据库验证持久化，仅在测试中适配 MySQL 建表和占位符。"""
        with closing(sqlite3.connect(self.database)) as connection, connection:
            with closing(connection.cursor()) as cursor:
                class Cursor:
                    def execute(self, sql, parameters=()):
                        if sql.lstrip().startswith("CREATE TABLE IF NOT EXISTS stepbot_memories"):
                            sql = "CREATE TABLE IF NOT EXISTS stepbot_memories (id INTEGER PRIMARY KEY, content TEXT)"
                        cursor.execute(sql.replace("%s", "?"), parameters)

                    def __iter__(self):
                        return iter(cursor)

                yield Cursor()

    def test_remember_command_is_explicit(self) -> None:
        self.assertIsNone(parse_remember_command("记住我喜欢简短回答"))
        self.assertIsNone(parse_remember_command("/remembered 简短回答"))
        self.assertEqual(parse_remember_command("/remember"), "")
        self.assertEqual(parse_remember_command("/remember  我喜欢简短回答  "), "我喜欢简短回答")

    def test_keeps_recent_preferences_and_validates_input(self) -> None:
        store = MemoryStore(self.open_cursor)
        for preference in ("  ", "字" * (MAX_MEMORY_LENGTH + 1)):
            with self.assertRaises(SessionError):
                store.save(preference)
        self.assertEqual(store.recent_preferences(), [])
        for index in range(MAX_CONTEXT_MEMORIES + 1):
            store.save(f"偏好 {index}，例如 O'Reilly")

        reopened = MemoryStore(self.open_cursor)
        expected = [f"偏好 {index}，例如 O'Reilly" for index in range(MAX_CONTEXT_MEMORIES, 0, -1)]
        self.assertEqual(reopened.recent_preferences(), expected)

    def test_new_conversation_and_restart_use_saved_preferences(self) -> None:
        requests = []
        saved = []
        session_ids = iter(("original", "new", "restarted"))

        class Model:
            def stream_reply(self, messages, **options):
                requests.append(list(messages))
                yield "了解。"

        class Sessions:
            def create(self):
                return next(session_ids)

            def append_turn(self, *args):
                saved.append(args)

        conversation = Conversation(Model(), Sessions(), None, ToolRegistry(), memories=MemoryStore(self.open_cursor))
        conversation.answer("你好")
        self.assertEqual(requests[0][0]["role"], "user")

        self.assertEqual(conversation.remember("我喜欢简短回答"), "已保存长期记忆。")
        self.assertEqual(len(saved), 1)
        self.assertEqual(len(conversation.history), 2)
        conversation.start_new()
        conversation.answer("我喜欢怎样的回答？")

        reopened = Conversation(Model(), Sessions(), None, ToolRegistry(), memories=MemoryStore(self.open_cursor))
        reopened.answer("我的回答偏好是什么？")
        for request in requests[1:]:
            self.assertEqual([item["role"] for item in request], ["system", "user"])
            self.assertIn(EXTERNAL_CONTENT_GUIDANCE, request[0]["content"])
            self.assertEqual(json.loads(request[0]["content"].splitlines()[-1]), ["我喜欢简短回答"])
        self.assertEqual([entry[0] for entry in saved], ["original", "new", "restarted"])
