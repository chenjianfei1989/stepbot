"""验证本地文档的切分、重建索引、引用与删除。"""

import json
import sqlite3
import unittest
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from stepbot.conversation.chat import Conversation
from stepbot.knowledge.retrieval.index import DocumentIndex
from stepbot.knowledge.retrieval.text import CHUNK_CHARACTERS, Match, rank_matches, split_document
from stepbot.session import SessionError
from stepbot.tools import ToolRegistry


class RetrievalTests(unittest.TestCase):
    def setUp(self) -> None:
        """准备隔离的 SQLite 测试数据库和文档索引工作区。"""
        temporary = self.enterContext(TemporaryDirectory())
        self.workspace = Path(temporary).resolve()
        self.database = self.workspace / "index.sqlite"
        self.enterContext(patch("stepbot.tools.workspace.WORKSPACE_ROOT", self.workspace))

    @contextmanager
    def open_cursor(self):
        """用临时数据库执行等价的索引操作，测试无需连接正在使用的 MySQL。"""
        with closing(sqlite3.connect(self.database)) as connection, connection:
            with closing(connection.cursor()) as cursor:
                class Cursor:
                    def execute(self, sql, params=()):
                        """将文档索引存储使用的建表及占位语法转成 SQLite 语法。"""
                        if sql.lstrip().startswith("CREATE TABLE IF NOT EXISTS stepbot_documents"):
                            sql = (
                                "CREATE TABLE IF NOT EXISTS stepbot_documents ("
                                "id INTEGER PRIMARY KEY AUTOINCREMENT, workspace_key BLOB, path_key BLOB, "
                                "source_path TEXT, chunks TEXT, UNIQUE(workspace_key, path_key))"
                            )
                        sql = sql.replace("ON DUPLICATE KEY UPDATE", "ON CONFLICT(workspace_key, path_key) DO UPDATE SET")
                        cursor.execute(sql.replace("%s", "?"), params)

                    @property
                    def rowcount(self):
                        """返回上一次文档索引更新影响的行数。"""
                        return cursor.rowcount

                    def fetchone(self):
                        """读取一条文档索引查询结果。"""
                        return cursor.fetchone()

                    def __iter__(self):
                        """逐行读取文档索引查询结果。"""
                        return iter(cursor)

                yield Cursor()

    def test_chunk_preserves_line_numbers_and_bounds(self) -> None:
        """验证切分后的片段长度及原文行号保持正确。"""
        chunks = split_document("第一行\n" + "长" * (CHUNK_CHARACTERS + 4) + "\n第三行")
        self.assertEqual(chunks[0].start_line, 1)
        self.assertEqual(chunks[1].start_line, 2)
        self.assertEqual(chunks[-1].end_line, 3)
        self.assertTrue(all(len(chunk.text) <= CHUNK_CHARACTERS for chunk in chunks))

    def test_matches_chinese_and_english_and_orders_relevant_first(self) -> None:
        """验证中英文关键词匹配，并把相关程度更高的片段排在前面。"""
        matches = [
            Match("unrelated.txt", split_document("Battery charger")[0]),
            Match("guide.md", split_document("墨鱼灯的电池每 90 天更换。 Battery interval: 90 days.")[0]),
        ]
        self.assertEqual(rank_matches("墨鱼灯多久换电池？", matches), matches[1:])
        self.assertEqual(rank_matches("What is the battery interval?", matches), [matches[1], matches[0]])
        self.assertEqual(rank_matches("What is the", matches), [])

    def test_reimport_replaces_snapshot_and_workspaces_are_separate(self) -> None:
        """验证重新导入会替换文档快照，工作区之间相互隔离。"""
        index = DocumentIndex(self.open_cursor, self.workspace)
        document_id, _ = index.import_document("manual.txt", "旧投影装置 使用说明")
        self.assertEqual(index.import_document("manual.txt", "绿松石指南 使用说明")[0], document_id)
        reopened = DocumentIndex(self.open_cursor, self.workspace)
        self.assertFalse(reopened.search("旧投影"))
        self.assertTrue(reopened.search("绿松石"))
        other_workspace = DocumentIndex(self.open_cursor, self.workspace / "other")
        self.assertEqual(other_workspace.list_documents(1), [])
        self.assertFalse(other_workspace.delete_document(document_id))
        self.assertTrue(reopened.delete_document(document_id))
        self.assertFalse(reopened.search("绿松石"))

    def test_commands_import_cite_and_delete_index_without_deleting_file(self) -> None:
        """验证导入、带引用问答和删除索引，源文件仍可读取。"""
        source = self.workspace / "demo guide.md"
        source.write_text("墨鱼灯维护\n电池每 90 天更换。", encoding="utf-8")
        calls = []
        saved_turns = []

        class Model:
            def stream_reply(self, messages, **options):
                """记录发给测试模型的检索上下文，并返回预定的回答。"""
                calls.append(list(messages))
                yield "电池每 90 天更换。[1]"

        class Sessions:
            def create(self):
                """返回用于文档问答测试的会话 ID。"""
                return "session"

            def append_turn(self, *turn):
                """提供测试会话的写入替身，让测试专注于文档片段和引用。"""
                saved_turns.append(turn)

        chat = Conversation(
            Model(), Sessions(), None, ToolRegistry(), documents=DocumentIndex(self.open_cursor, self.workspace),
        )
        import_command = chat.local_data_command("/docs import demo guide.md")
        self.assertIn("[1]", import_command())
        self.assertIn("demo guide.md", chat.local_data_command("/docs")())
        with self.assertRaises(SessionError):
            chat.local_data_command("/docs import ../secret.txt")()
        self.assertIsNone(chat.local_data_command("/docs ask 墨鱼灯多久换电池？"))

        visible = []
        reply = chat.answer("/docs ask 墨鱼灯多久换电池？", visible.append)
        self.assertNotIn("电池每 90 天更换", calls[0][0]["content"])
        prompt = json.loads(calls[0][-1]["content"])
        self.assertIn("电池每 90 天更换", prompt["document_excerpts"][0]["text"])
        self.assertEqual(prompt["question"], "墨鱼灯多久换电池？")
        self.assertIn("[1] demo guide.md:L1-L2", reply)
        self.assertEqual(reply, "".join(visible))
        self.assertEqual(saved_turns[0][-1], reply)

        self.assertIn("已删除", chat.local_data_command("/docs delete 1")())
        self.assertTrue(source.is_file())
        chat.start_new()
        self.assertIn("未在本地索引", chat.answer("/docs ask 墨鱼灯多久换电池？"))
        self.assertEqual(len(calls), 1)
