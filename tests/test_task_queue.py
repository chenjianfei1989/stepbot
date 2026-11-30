"""验证后台问答与终端对话并行，以及任务状态和结果的持久化。"""

import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
from unittest.mock import ANY, Mock, PropertyMock, patch

from stepbot.conversation.chat import Conversation
from stepbot.model import ModelError
from stepbot.session import SessionError
from stepbot.tasks.commands import manage_tasks, parse_tasks_command
from stepbot.tasks.store import TaskStore
from stepbot.tasks.worker import TaskQueue
from stepbot.tools import ToolRegistry


class TaskQueueTests(unittest.TestCase):
    def setUp(self) -> None:
        """为任务队列测试准备独立的工作目录和存储。"""
        self.workspace = Path(self.enterContext(TemporaryDirectory()))
        self.database = self.workspace / "tasks.sqlite"
        self.now = 1000
        self.store = TaskStore(self.open_cursor, self.workspace)

    @contextmanager
    def open_cursor(self):
        """用 SQLite 文件保存测试任务，仍执行实际查询和状态更新条件。"""
        with closing(sqlite3.connect(self.database, isolation_level=None)) as connection:
            connection.create_function("CONCAT", 2, lambda first, second: first + second)
            connection.create_function("CHAR_LENGTH", 1, len)
            connection.create_function("UTC_TIMESTAMP", 1, lambda precision: self.now)
            connection.create_function("TIMESTAMPADD", 3, lambda unit, seconds, now: now + seconds)
            with closing(connection.cursor()) as cursor:
                def execute(sql, parameters=()):
                    """把任务表使用的 MySQL 语法转换成 SQLite 语法并执行。"""
                    if sql.lstrip().startswith("CREATE TABLE"):
                        sql = (
                            "CREATE TABLE IF NOT EXISTS stepbot_background_tasks ("
                            "id INTEGER PRIMARY KEY AUTOINCREMENT, workspace_key BLOB, profile TEXT, "
                            "state TEXT DEFAULT 'queued', receiving INTEGER DEFAULT 0, prompt TEXT, outcome TEXT, "
                            "revision INTEGER DEFAULT 0, lease_until INTEGER)"
                        )
                    elif sql.startswith("SHOW COLUMNS"):
                        sql = "SELECT name FROM pragma_table_info('stepbot_background_tasks') WHERE name = %s"
                    sql = sql.replace("TIMESTAMPADD(SECOND,", "TIMESTAMPADD('SECOND',")
                    return cursor.execute(sql.replace("%s", "?"), parameters)

                yield CursorAdapter(cursor, execute)

    def test_background_reply_leaves_foreground_conversation_available(self) -> None:
        """验证后台任务生成回复时前台仍能继续对话。"""
        release_reply = Event()

        class Model:
            def stream_reply(self, messages, **options):
                """模拟前台和后台收到各自的模型回复。"""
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
            """发送前台命令并收集处理结果。"""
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
        """验证只有匹配的工作区和配置能领取任务并保存失败结果。"""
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
        model.stream_reply.assert_called_once_with([{"role": "user", "content": "独立问题"}], check_cancelled=ANY)
        with self.assertRaises(SessionError):
            other_workspace.get(identifier)

    def test_append_keeps_new_claim_and_cancel_rejects_old_writes(self) -> None:
        """验证追加指令后保留新领取记录且取消会拒绝旧结果。"""
        queue = TaskQueue(self.store, Mock(), "default")
        identifier = queue.submit("原问题")
        first = self.store.claim("default")
        self.store.mark_receiving(first)

        def command(text):
            """执行任务管理命令以模拟追加或取消。"""
            return manage_tasks(queue, parse_tasks_command(text))

        self.assertIn("重新排队", command(f"/tasks append T{identifier} 补充  保留空格"))
        queue.append(identifier, "第二条")
        self.assertEqual(self.store.get(identifier).state, "queued")
        claimed = self.store.claim("default")
        self.assertEqual(claimed.id, first.id)
        self.assertEqual(claimed.prompt, "原问题\n\n补充说明：补充  保留空格\n\n补充说明：第二条")
        self.store.mark_receiving(first)
        self.store.finish(first, "completed", "旧回复")
        self.assertFalse(self.store.get(identifier).receiving)
        self.assertEqual(self.store.get(identifier).state, "running")
        with self.assertRaisesRegex(SessionError, "8000"):
            queue.append(identifier, "超" * 7980)

        self.assertIn("已取消", command(f"/tasks cancel T{identifier}"))
        self.store.finish(claimed, "failed", "取消后的模型错误")
        self.assertIsNone(self.store.get(identifier).outcome)
        self.assertIn("已取消", command(f"/tasks show T{identifier}"))
        with self.assertRaisesRegex(SessionError, "已结束"):
            queue.append(identifier, "无效说明")

        queued = queue.submit("取消排队中的任务")
        queue.cancel(queued)
        self.assertIsNone(self.store.claim("default"))

    def test_append_interrupts_old_stream_and_regenerates_with_instruction(self) -> None:
        """验证追加指令会中止旧回复并按新指令重新生成。"""
        streaming = Event()
        instruction_saved = Event()
        closed = Event()
        old_stream_continued = Event()
        regenerated = Event()

        class Model:
            def stream_reply(self, messages, *, check_cancelled):
                """用流式响应模拟旧回复和按新指令生成的回复。"""
                check_cancelled()
                if "补充说明：用 Java 对比" in messages[0]["content"]:
                    yield "依据补充说明重新生成"
                    regenerated.set()
                    return
                try:
                    streaming.set()
                    if not instruction_saved.wait(5):
                        raise ModelError("等待追加说明超时。")
                    deadline = monotonic() + 5
                    while monotonic() < deadline:
                        check_cancelled()
                        sleep(0.01)
                    old_stream_continued.set()
                    yield "旧回复"
                finally:
                    closed.set()

        queue = TaskQueue(self.store, Model(), "default")
        with patch("stepbot.tasks.worker._HEARTBEAT_SECONDS", 0.01), queue.running():
            identifier = queue.submit("解释生成器")
            try:
                self.assertTrue(streaming.wait(5))
                queue.append(identifier, "用 Java 对比")
            finally:
                instruction_saved.set()
            self.assertTrue(closed.wait(5))
            self.assertFalse(old_stream_continued.is_set())
            self.assertTrue(regenerated.wait(5))
        self.assertEqual(self.store.get(identifier).outcome, "依据补充说明重新生成")

    def test_expired_claim_is_recovered_once_and_keeps_saved_results(self) -> None:
        """验证过期任务只会被收回一次且保留已保存结果。"""
        finished = self.store.add("default", "已完成任务")
        self.store.finish(self.store.claim("default"), "completed", "保存的结果")
        identifier = self.store.add("default", "中断任务")
        previous = self.store.claim("default")
        self.store.mark_receiving(previous)

        reopened = TaskStore(self.open_cursor, self.workspace)
        other = TaskStore(self.open_cursor, self.workspace)
        self.assertIsNone(reopened.claim("default"))
        self.now += 45
        self.assertFalse(self.store.renew_lease(previous))
        self.store.finish(previous, "completed", "已过期的结果")
        self.assertIsNone(self.store.get(identifier).outcome)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda store: store.claim("default"), (reopened, other)))
        claimed, = [result for result in results if result is not None]
        self.assertEqual(claimed.id, identifier)
        self.assertGreater(claimed.revision, previous.revision)
        self.assertFalse(reopened.get(identifier).receiving)
        self.store.finish(previous, "failed", "旧执行的错误")
        reopened.finish(claimed, "completed", "恢复成功")
        self.assertEqual(other.get(identifier).outcome, "恢复成功")
        self.assertEqual(other.get(finished).outcome, "保存的结果")
        self.assertIsNone(other.claim("default"))

    def test_ticket_respects_workspace_profile_and_revision(self) -> None:
        """验证任务凭据必须匹配工作区、配置和版本。"""
        identifier = self.store.add("default", "派发测试")
        before_append = self.store.pending("default")
        self.assertTrue(self.store.append(identifier, "补充", 100))
        current = self.store.pending("default")
        other = TaskStore(self.open_cursor, self.workspace / "other")
        self.assertIsNone(other.claim("default", current))
        self.assertIsNone(self.store.claim("other-profile", current))
        self.assertIsNone(self.store.claim("default", before_append))
        self.assertEqual(self.store.claim("default", current).id, identifier)
        self.assertIsNone(self.store.claim("default", current))

    def test_list_displays_dispatch_error_from_a_single_read(self) -> None:
        """验证任务列表一次读取即可显示派发错误。"""
        queue = TaskQueue(self.store, Mock(), "default")
        # 模拟后台线程在终端查询期间恢复连接，下一次读取已经没有错误。
        with patch.object(
            TaskQueue, "dispatch_error", new_callable=PropertyMock, create=True,
            side_effect=["连接暂时不可用。", None],
        ) as dispatch_error:
            info = manage_tasks(queue, ["list"])
        self.assertIn("最近一次派发失败：连接暂时不可用。", info)
        dispatch_error.assert_called_once_with()

    def test_stop_requeues_claim_that_arrives_during_shutdown(self) -> None:
        """验证停止期间拿到的任务会放回队列。"""
        claiming = Event()
        release = Event()
        identifier = self.store.add("default", "退出时仍在领取的任务")
        model = Mock()

        def claim(profile):
            """模拟在停止过程中领取任务。"""
            claiming.set()
            if not release.wait(5):
                return None
            return self.store.claim(profile)

        queue = TaskQueue(self.store, model, "default", claim_task=claim)
        with queue.running():
            try:
                self.assertTrue(claiming.wait(5))
                queue.request_stop()
            finally:
                release.set()
        model.stream_reply.assert_not_called()
        self.assertEqual(self.store.get(identifier).state, "queued")
        self.assertEqual(self.store.claim("default").id, identifier)

    def test_waiting_model_keeps_its_claim_through_heartbeat(self) -> None:
        """验证等待模型时工作进程会定期延长领取期限。"""
        waiting = Event()
        release = Event()
        renewed = Event()

        class Model:
            def stream_reply(self, messages, **options):
                """模拟等待一段时间后才返回模型回复。"""
                waiting.set()
                if not release.wait(5):
                    raise ModelError("等待测试信号超时。")
                yield "正常完成"

        renew = self.store.renew_lease

        def record_renewal(task):
            """记录领取期限的续期操作。"""
            result = renew(task)
            if result and self.now >= 1030:
                renewed.set()
            return result

        queue = TaskQueue(self.store, Model(), "default")
        other = TaskStore(self.open_cursor, self.workspace)
        with (
            patch("stepbot.tasks.worker._HEARTBEAT_SECONDS", 0.01),
            patch.object(self.store, "renew_lease", side_effect=record_renewal),
            queue.running(),
        ):
            identifier = queue.submit("等待模型响应")
            try:
                self.assertTrue(waiting.wait(5))
                self.now += 30
                self.assertTrue(renewed.wait(5))
                self.now += 16
                self.assertIsNone(other.claim("default"))
            finally:
                release.set()
        self.assertEqual(other.get(identifier).outcome, "正常完成")


class CursorAdapter:
    def __init__(self, cursor, execute):
        """保存 SQLite 游标和替换后的 SQL 执行函数。"""
        self._cursor = cursor
        self.execute = execute

    def __iter__(self):
        """遍历 SQLite 游标中的查询结果。"""
        return iter(self._cursor)

    def __getattr__(self, name):
        """把适配器未定义的属性查询转发给 SQLite 游标。"""
        return getattr(self._cursor, name)
