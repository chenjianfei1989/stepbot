"""验证队列选择、RabbitMQ 消息确认和派发失败后的重试。"""

import json
import os
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest.mock import MagicMock, Mock, patch

from stepbot.config import ConfigError
from stepbot.session import SessionError, SessionStore
from stepbot.tasks.dispatch import BACKEND_SETTING, URL_SETTING, load_task_dispatch
from stepbot.tasks.store import ClaimedTask, TaskStore, TaskTicket
from stepbot.tasks.worker import TaskQueue


class DispatchConfigurationTests(unittest.TestCase):
    def test_mysql_is_default_and_unknown_backend_is_rejected(self):
        """验证 MySQL 为默认派发方式，并拒绝未知后端名称。"""
        with patch("stepbot.tasks.dispatch.read_settings", side_effect=lambda defaults: defaults):
            self.assertIsNone(load_task_dispatch(Mock()))
        with patch("stepbot.tasks.dispatch.read_settings", return_value={"STEPBOT_TASK_BACKEND": "other"}):
            with self.assertRaisesRegex(ConfigError, "mysql 或 rabbitmq"):
                load_task_dispatch(Mock())


@unittest.skipUnless(find_spec("pika"), "此组测试需要 uv run --extra rabbitmq")
class RabbitDispatchTests(unittest.TestCase):
    def setUp(self):
        """建立模拟 RabbitMQ 通道和一条待派发的测试票据。"""
        from stepbot.tasks import rabbitmq

        self.rabbitmq = rabbitmq
        self.store = Mock()
        self.store.pending.return_value = TaskTicket(31, 4)
        self.store.route.return_value = "stepbot.tasks.test"
        self.dispatch = rabbitmq.RabbitTaskDispatch(self.store, "amqp://guest:guest@localhost:5672/%2F")
        self.connect = self.enterContext(patch.object(rabbitmq.pika, "BlockingConnection", return_value=MagicMock()))
        self.channel = self.connect.return_value.__enter__.return_value.channel.return_value

    def test_published_ticket_is_consumed_before_the_store_can_claim(self):
        """验证消息经过发布确认和消费后，才向存储层申请领取。"""
        self.store.claim.return_value = ClaimedTask(31, 5, "只保存在数据库的问题")
        self.channel.basic_get.side_effect = [
            (None, None, None),
            (Mock(delivery_tag=1), None, b'{"id":31,"revision":4}'),
        ]
        self.channel.basic_ack.side_effect = lambda **_: self.store.claim.assert_called_once_with(
            "default", TaskTicket(31, 4),
        )
        self.assertEqual(self.dispatch.claim("default"), self.store.claim.return_value)
        self.channel.queue_declare.assert_called_once_with(queue="stepbot.tasks.test", durable=True)
        self.channel.confirm_delivery.assert_called_once()
        published = self.channel.basic_publish.call_args.kwargs
        self.assertEqual(json.loads(published["body"]), {"id": 31, "revision": 4})
        self.assertEqual(published["properties"].delivery_mode, 2)
        self.channel.basic_ack.assert_called_once_with(delivery_tag=1)

    def test_broker_outage_does_not_claim_and_failed_ack_keeps_valid_lease(self):
        """验证连接失败时不领取任务，确认失败时仍保留已经取得的租约。"""
        error = self.rabbitmq.pika.exceptions.AMQPConnectionError
        self.connect.side_effect = error
        with self.assertRaisesRegex(SessionError, "RabbitMQ 暂时无法派发"):
            self.dispatch.claim("default")
        self.store.claim.assert_not_called()

        self.connect.side_effect = None
        self.channel.basic_get.return_value = Mock(delivery_tag=1), None, b'{"id":31,"revision":4}'
        self.channel.basic_ack.side_effect = error
        self.store.claim.return_value = ClaimedTask(31, 5, "测试问题")
        self.assertEqual(self.dispatch.claim("default"), self.store.claim.return_value)

    def test_bad_ticket_is_acknowledged_without_claiming(self):
        """验证格式错误的票据可以确认丢弃，且不会触发数据库领取。"""
        self.channel.basic_get.return_value = Mock(delivery_tag=2), None, b'{"id":true,"revision":4}'
        self.assertIsNone(self.dispatch.claim("default"))
        self.store.claim.assert_not_called()
        self.channel.basic_ack.assert_called_once_with(delivery_tag=2)


@unittest.skipUnless(os.environ.get("STEPBOT_RABBITMQ_TEST_URL"), "待提供 RabbitMQ 实例执行集成验证")
@unittest.skipUnless(find_spec("pika"), "此组测试需要 uv run --extra rabbitmq")
class RabbitIntegrationTests(unittest.TestCase):
    def test_same_task_runs_through_mysql_and_rabbitmq(self):
        """用同一问题实测 MySQL 和 RabbitMQ 两种派发方式的结果。"""
        import pika

        class Model:
            def stream_reply(self, messages, *, check_cancelled):
                """根据任务正文返回可比较的固定回复，并接收取消检查。"""
                check_cancelled()
                yield "验证回复：" + messages[0]["content"]

        url = os.environ["STEPBOT_RABBITMQ_TEST_URL"]
        session = SessionStore()
        with TemporaryDirectory(prefix="stepbot-rabbit-test-") as directory:
            store = TaskStore(session.cursor, Path(directory))
            created = []
            try:
                for backend in ("mysql", "rabbitmq"):
                    with patch.dict(os.environ, {BACKEND_SETTING: backend, URL_SETTING: url}):
                        dispatch = load_task_dispatch(store)
                    queue = TaskQueue(store, Model(), "default", claim_task=dispatch)
                    with queue.running():
                        identifier = queue.submit("解释 Python 生成器")
                        created.append(identifier)
                        deadline = monotonic() + 8
                        while monotonic() < deadline and store.get(identifier).state != "completed":
                            sleep(0.05)
                        self.assertEqual(store.get(identifier).outcome, "验证回复：解释 Python 生成器", queue.dispatch_error)
            finally:
                # 任务 ID 与临时目录队列名都由本次测试生成。
                with session.cursor() as cursor:
                    for identifier in created:
                        cursor.execute("DELETE FROM stepbot_background_tasks WHERE id = %s", (identifier,))
                parameters = pika.URLParameters(url)
                parameters.connection_attempts = 1
                parameters.stack_timeout = 5
                try:
                    with pika.BlockingConnection(parameters) as connection:
                        connection.channel().queue_delete(queue=store.route("default"))
                except (pika.exceptions.AMQPError, OSError):
                    pass
