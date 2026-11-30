"""通过 RabbitMQ 发布和领取任务票据，使用 MySQL 租约执行任务。"""

import json
from urllib.parse import urlsplit

import pika

from ..config import ConfigError
from ..session import SessionError
from .store import ClaimedTask, TaskStore, TaskTicket


def _decode_ticket(body: bytes) -> TaskTicket | None:
    """忽略无法识别的消息，避免把非法编号带入查询。"""
    if len(body) > 128:
        return None
    try:
        ticket = json.loads(body)
    except (ValueError, UnicodeError, RecursionError):
        return None
    if not isinstance(ticket, dict) or ticket.keys() != {"id", "revision"}:
        return None
    identifier, revision = ticket["id"], ticket["revision"]
    if type(identifier) is int and type(revision) is int and 0 < identifier < 2**64 and 0 <= revision < 2**64:
        return TaskTicket(identifier, revision)
    return None


class RabbitTaskDispatch:
    """先从 RabbitMQ 收到票据，再尝试申请对应数据库记录的租约。"""

    def __init__(self, store: TaskStore, url: str) -> None:
        """校验 RabbitMQ 地址，并设置建立连接及等待确认的时限。"""
        try:
            address = urlsplit(url)
            if address.scheme not in ("amqp", "amqps") or not address.hostname:
                raise ValueError
            self._parameters = pika.URLParameters(url)
        except (ValueError, TypeError, KeyError):
            raise ConfigError("请将 STEPBOT_RABBITMQ_URL 设为有效的 amqp:// 或 amqps:// 地址。") from None
        self._parameters.connection_attempts = 1
        self._parameters.socket_timeout = 3
        self._parameters.stack_timeout = 6
        self._parameters.blocked_connection_timeout = 5
        self._parameters.heartbeat = 10
        self._store = store

    def claim(self, profile: str) -> ClaimedTask | None:
        """派发或读取任务票据，以当前票据申请 MySQL 租约并确认消息。"""
        pending = self._store.pending(profile)
        if pending is None:
            return None
        queue = self._store.route(profile)
        claimed = None
        try:
            # 连接仅在派发期间使用。模型等待较久时也无需占用 RabbitMQ 连接。
            with pika.BlockingConnection(self._parameters) as connection:
                channel = connection.channel()
                channel.queue_declare(queue=queue, durable=True)
                delivery, _, body = channel.basic_get(queue=queue, auto_ack=False)
                if delivery is None:
                    # MySQL 中的待领取行同时是待派发记录。发布失败时，下次可再次尝试。
                    channel.confirm_delivery()
                    channel.basic_publish(
                        exchange="", routing_key=queue, mandatory=True,
                        body=json.dumps({"id": pending.id, "revision": pending.revision}).encode("ascii"),
                        properties=pika.BasicProperties(content_type="application/json", delivery_mode=2),
                    )
                    delivery, _, body = channel.basic_get(queue=queue, auto_ack=False)
                if delivery is not None:
                    ticket = _decode_ticket(body)
                    if ticket is not None:
                        claimed = self._store.claim(profile, ticket)
                    # 租约由 MySQL 接管。无效、过期或重复的票据也可以安全确认。
                    channel.basic_ack(delivery_tag=delivery.delivery_tag)
        except (pika.exceptions.AMQPError, OSError):
            if claimed is None:
                raise SessionError("RabbitMQ 暂时无法派发后台任务，请检查连接和队列权限。") from None
            # 已取得租约时继续执行。确认失败引起的重投会被任务版本挡住。
        return claimed
