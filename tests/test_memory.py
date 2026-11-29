"""验证显式保存、跨会话读取和模型上下文中的长期偏好。"""

import json
import sqlite3
import unittest
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from stepbot.conversation.chat import Conversation
from stepbot.knowledge.memory import MAX_CONTEXT_MEMORIES, MAX_MEMORY_LENGTH, MEMORY_PAGE_SIZE, MemoryStore
from stepbot.knowledge.memory_commands import manage_memories, parse_memory_command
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
                            sql = (
                                "CREATE TABLE IF NOT EXISTS stepbot_memories "
                                "(id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT)"
                            )
                        sql = sql.replace("LOCATE(%s, content)", "instr(content, %s)")
                        cursor.execute(sql.replace("%s", "?"), parameters)

                    @property
                    def rowcount(self):
                        return cursor.rowcount

                    def fetchone(self):
                        return cursor.fetchone()

                    def __iter__(self):
                        return iter(cursor)

                yield Cursor()

    def test_remember_command_is_explicit(self) -> None:
        self.assertIsNone(parse_memory_command("记住我喜欢简短回答"))
        self.assertIsNone(parse_memory_command("/remembered 简短回答"))
        self.assertIsNone(parse_memory_command("/memory-old"))
        self.assertEqual(parse_memory_command("/remember"), ("/remember", ""))
        self.assertEqual(parse_memory_command("/remember  我喜欢简短回答  "), ("/remember", "我喜欢简短回答"))
        self.assertEqual(parse_memory_command("/memory search 中文 回答"), ("/memory", "search 中文 回答"))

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
        session_ids = iter(("original", "new", "restarted", "after-delete"))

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
        self.assertEqual(reopened.memory_command("/memory", "delete 1"), "已删除长期记忆 [1]。")
        reopened.start_new()
        reopened.answer("我的回答偏好是什么？")
        self.assertEqual([message["role"] for message in requests[-1]], ["user"])
        self.assertEqual([entry[0] for entry in saved], ["original", "new", "restarted", "after-delete"])

    def test_memory_management_uses_ids_and_literal_search(self) -> None:
        store = MemoryStore(self.open_cursor)
        self.assertIn("无记录", manage_memories(store, ""))
        store.save("中文回答含有 %_ 示例")
        store.save("中文 回答也可以换行\n第二行")
        self.assertIn("[2] 中文 回答也可以换行\n    第二行", manage_memories(store, "list"))
        self.assertEqual(manage_memories(store, "search %_"), "长期记忆搜索结果\n[1] 中文回答含有 %_ 示例")

        self.assertIn("已更新", manage_memories(store, "update 1 喜欢 Java 示例"))
        self.assertIn("已更新", manage_memories(store, "update 1 喜欢 Java 示例"))
        self.assertEqual(store.recent_preferences()[-1], "喜欢 Java 示例")
        self.assertIn("无记录", manage_memories(store, "search %_"))
        self.assertIn("已删除", manage_memories(store, "delete 1"))
        self.assertIn("找不到", manage_memories(store, "delete 1"))
        self.assertIn("找不到", manage_memories(store, "update 1 不存在"))
        self.assertEqual([entry[0] for entry in store.list_entries(1)], [2])

    def test_memory_commands_validate_before_modifying_records(self) -> None:
        store = MemoryStore(self.open_cursor)
        store.save("保留这条记录")
        for command in (
            "search", "update 1", "update x 内容", "update 1 " + "字" * (MAX_MEMORY_LENGTH + 1),
            "delete 0", "delete 1 附带文字", "delete " + "9" * 24, "list 0", "unknown",
        ):
            with self.subTest(command=command), self.assertRaises(SessionError):
                manage_memories(store, command)
        self.assertEqual(store.list_entries(1), [(1, "保留这条记录")])

    def test_memory_list_can_reach_older_records(self) -> None:
        store = MemoryStore(self.open_cursor)
        for index in range(1, MEMORY_PAGE_SIZE + 2):
            store.save(f"通用偏好 {index}")
        first_page = manage_memories(store, "list")
        self.assertNotIn("[1] ", first_page)
        self.assertIn("/memory list 2", first_page)
        self.assertIn("[1] 通用偏好 1", manage_memories(store, "list 2"))
        self.assertIn("仅显示最新的 20 条", manage_memories(store, "search 通用偏好"))
