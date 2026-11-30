"""验证关系图谱的存取、命令解析和最短路径。"""

import sqlite3
import unittest
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from stepbot.conversation.chat import Conversation
from stepbot.knowledge.graph import Edge, GraphStore, find_shortest_path
from stepbot.knowledge.graph_commands import manage_graph, parse_graph_command
from stepbot.session import SessionError
from stepbot.tools import ToolRegistry


class GraphTests(unittest.TestCase):
    def setUp(self) -> None:
        """创建隔离的 SQLite 测试数据库，模拟图谱的持久化存储。"""
        temporary = self.enterContext(TemporaryDirectory())
        self.workspace = Path(temporary).resolve()
        self.database = self.workspace / "graph.sqlite"

    @contextmanager
    def open_cursor(self):
        """复用临时数据库来模拟跨连接的图谱存取。"""
        with closing(sqlite3.connect(self.database)) as connection, connection:
            with closing(connection.cursor()) as cursor:
                class Cursor:
                    def execute(self, sql, params=()):
                        """将图谱存储发出的建表和参数占位语句转换成 SQLite 可执行的形式。"""
                        if sql.lstrip().startswith("CREATE TABLE IF NOT EXISTS stepbot_graph_edges"):
                            sql = (
                                "CREATE TABLE IF NOT EXISTS stepbot_graph_edges (workspace_key BLOB, "
                                "source_entity TEXT, relation_type TEXT, target_entity TEXT, "
                                "PRIMARY KEY (workspace_key, source_entity, relation_type, target_entity))"
                            )
                        sql = sql.replace("ON DUPLICATE KEY UPDATE", "ON CONFLICT DO UPDATE SET")
                        cursor.execute(sql.replace("%s", "?"), params)

                    @property
                    def rowcount(self):
                        """返回上一次 SQL 修改的行数。"""
                        return cursor.rowcount

                    def __iter__(self):
                        """逐行读取图谱查询结果。"""
                        return iter(cursor)

                yield Cursor()

    def test_breadth_first_search_finds_shortest_directed_path_through_cycle(self) -> None:
        """验证含环的有向图也能找到边数最少的路径。"""
        first = Edge("项目", "使用", "短路径")
        second = Edge("短路径", "连接", "数据库")
        edges = [
            Edge("项目", "使用", "长路径"), Edge("长路径", "中转", "网关"),
            Edge("网关", "连接", "数据库"), Edge("网关", "返回", "项目"), first, second,
        ]
        self.assertEqual(find_shortest_path(edges, "项目", "数据库"), [first, second])
        self.assertIsNone(find_shortest_path(edges, "数据库", "项目"))
        self.assertEqual(find_shortest_path(edges, "数据库", "数据库"), [])
        self.assertIsNone(find_shortest_path(edges, "未知", "未知"))

    def test_stores_typed_edges_and_isolates_workspaces(self) -> None:
        """验证关系类型可保存，查询按工作区隔离。"""
        store = GraphStore(self.open_cursor, self.workspace)
        first = Edge("项目", "使用", "服务")
        alternative = Edge("项目", "维护", "服务")
        second = Edge("服务", "连接", "数据库")
        for edge in (first, first, alternative, second):
            store.add(edge)

        reopened = GraphStore(self.open_cursor, self.workspace)
        self.assertCountEqual(reopened.neighbors("服务"), [first, alternative, second])
        self.assertFalse(GraphStore(self.open_cursor, self.workspace / "other").delete(first))
        self.assertTrue(reopened.delete(first))
        self.assertFalse(reopened.delete(first))
        self.assertEqual(reopened.shortest_path("项目", "数据库"), [alternative, second])
        self.assertTrue(reopened.delete(second))
        self.assertIsNone(reopened.shortest_path("项目", "数据库"))

    def test_local_commands_allow_quoted_names_and_reject_bad_input(self) -> None:
        """验证关系命令支持带空格的引号参数，并拒绝无效输入。"""
        self.assertIsNone(parse_graph_command("/graphical"))
        self.assertEqual(parse_graph_command("/graph"), "")
        store = GraphStore(self.open_cursor, self.workspace)
        for command in ('add "未关闭', "add 项目 连接", 'add "" 使用 服务', "path 项目", "unknown"):
            with self.subTest(command=command), self.assertRaises(SessionError):
                manage_graph(store, command)

        class Sessions:
            def create(self):
                """返回图谱对话测试使用的会话 ID。"""
                return "fixture"

        class Model:
            def stream_reply(self, *args, **kwargs):
                """给当前对话提供固定的模型回复。"""
                raise AssertionError("图谱管理命令必须在本地处理。")

        conversation = Conversation(Model(), Sessions(), None, ToolRegistry(), graph=store)
        commands = (
            ('/graph add "项目 A" "负责维护" 服务', "已保存关系"),
            ("/graph add 服务 连接 数据库", "已保存关系"),
            ("/graph neighbors 服务", "项目 A ─[负责维护]→ 服务"),
            ('/graph path "项目 A" 数据库', "最短路径 · 2 条关系"),
            ("/graph delete 服务 连接 数据库", "已删除关系"),
            ('/graph path "项目 A" 数据库', "没有找到有向路径"),
        )
        for command, expected in commands:
            self.assertIn(expected, conversation.local_data_command(command)())
        self.assertEqual(conversation.history, [])
