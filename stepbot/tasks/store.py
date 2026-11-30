"""在 MySQL 保存后台任务及其执行结果。"""

import os
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from mysql.connector import Error
from mysql.connector.abstracts import MySQLCursorAbstract
from mysql.connector.errorcode import ER_DUP_FIELDNAME

from ..session import SessionError


_LEASE_SECONDS = 45
_CLAIMABLE = (
    "(state = 'queued' OR (state = 'running' AND (lease_until IS NULL OR lease_until <= UTC_TIMESTAMP(6))))"
)
_ACTIVE_CLAIM = (
    "workspace_key = %s AND id = %s AND revision = %s AND state = 'running' AND lease_until > UTC_TIMESTAMP(6)"
)


@dataclass(frozen=True)
class Task:
    id: int
    profile: str
    state: str
    receiving: bool
    prompt: str
    outcome: str | None = None


@dataclass(frozen=True)
class ClaimedTask:
    """后台线程领取时看到的任务版本和输入。"""

    id: int
    revision: int
    prompt: str


@dataclass(frozen=True)
class TaskTicket:
    """派发只使用任务编号和版本，问题正文留在 MySQL。"""

    id: int
    revision: int


class TaskStore:
    """查询按工作区隔离，后台线程只领取当前配置的任务。"""

    def __init__(
        self, open_cursor: Callable[[], AbstractContextManager[MySQLCursorAbstract]], workspace: Path,
    ) -> None:
        """绑定工作区与数据库游标，并创建或升级后台任务表。"""
        self._cursor = open_cursor
        self._workspace = sha256(os.path.normcase(str(workspace.resolve())).encode("utf-8")).digest()
        with self._cursor() as cursor:
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS stepbot_background_tasks (
                    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY COMMENT '后台任务数字 ID',
                    workspace_key BINARY(32) NOT NULL COMMENT '工作区路径摘要',
                    profile TEXT CHARACTER SET ascii COLLATE ascii_bin
                        NOT NULL COMMENT '提交时使用的模型配置名称',
                    state VARCHAR(12) NOT NULL DEFAULT 'queued' COMMENT '任务状态：排队、运行、完成、失败或已取消',
                    receiving TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否已收到第一个模型回复片段',
                    prompt TEXT NOT NULL COMMENT '用户提交的独立问题',
                    outcome LONGTEXT NULL COMMENT '完整回复或失败原因',
                    revision BIGINT UNSIGNED NOT NULL DEFAULT 0 COMMENT '每次领取或追加说明时递增的版本号',
                    lease_until DATETIME(6) NULL COMMENT '本次领取的有效期截止时间，使用 UTC',
                    KEY idx_background_tasks_queue (workspace_key, state, id)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='StepBot 工作区后台问答任务'
                """
            )
            self._ensure_column(
                cursor, "revision", "BIGINT UNSIGNED NOT NULL DEFAULT 0 COMMENT '任务版本号'",
            )
            self._ensure_column(
                cursor, "lease_until", "DATETIME(6) NULL COMMENT '本次领取的有效期截止时间，使用 UTC'",
            )

    @staticmethod
    def _ensure_column(cursor: MySQLCursorAbstract, name: str, definition: str) -> None:
        """升级旧任务表，保留已有记录。"""
        cursor.execute("SHOW COLUMNS FROM stepbot_background_tasks WHERE Field = %s", (name,))
        if cursor.fetchone() is not None:
            return
        try:
            cursor.execute(f"ALTER TABLE stepbot_background_tasks ADD COLUMN {name} {definition}")
        except Error as error:
            # 两个进程同时启动时，另一个进程可能刚刚添加了同一列。
            if error.errno != ER_DUP_FIELDNAME:
                raise

    def add(self, profile: str, prompt: str) -> int:
        """把问题按模型配置加入队列，返回数据库分配的任务编号。"""
        with self._cursor() as cursor:
            cursor.execute(
                "INSERT INTO stepbot_background_tasks (workspace_key, profile, prompt) VALUES (%s, %s, %s)",
                (self._workspace, profile, prompt),
            )
            return cursor.lastrowid

    def recent(self) -> tuple[Task, ...]:
        """列出工作区最近的任务及问题摘要。"""
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT id, profile, state, receiving, SUBSTRING(prompt, 1, 60) FROM stepbot_background_tasks "
                "WHERE workspace_key = %s ORDER BY id DESC LIMIT 20", (self._workspace,),
            )
            return tuple(Task(*row) for row in cursor)

    def get(self, identifier: int) -> Task:
        """读取当前工作区一条任务的完整状态和结果。"""
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT id, profile, state, receiving, prompt, outcome FROM stepbot_background_tasks "
                "WHERE workspace_key = %s AND id = %s", (self._workspace, identifier),
            )
            row = cursor.fetchone()
        if row is None:
            raise SessionError(f"找不到后台任务 T{identifier}。")
        return Task(*row)

    def route(self, profile: str) -> str:
        """为每个工作区和模型配置生成固定的队列名称。"""
        scope = sha256(self._workspace + profile.encode("utf-8")).hexdigest()
        return f"stepbot.tasks.{scope}"

    def pending(self, profile: str) -> TaskTicket | None:
        """查询下一项待派发的任务，保持原有任务状态。"""
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT id, revision FROM stepbot_background_tasks "
                f"WHERE workspace_key = %s AND profile = %s AND {_CLAIMABLE} ORDER BY id LIMIT 1",
                (self._workspace, profile),
            )
            row = cursor.fetchone()
        return TaskTicket(*row) if row is not None else None

    def claim(self, profile: str, ticket: TaskTicket | None = None) -> ClaimedTask | None:
        """领取排队或租约过期的任务，每次领取签发新版本。"""
        with self._cursor() as cursor:
            query = (
                "SELECT id, revision, prompt FROM stepbot_background_tasks "
                f"WHERE workspace_key = %s AND profile = %s AND {_CLAIMABLE}"
            )
            parameters = (self._workspace, profile)
            if ticket is not None:
                # RabbitMQ 重投旧版本时，只检查消息指定的记录。
                query += " AND id = %s AND revision = %s"
                parameters += (ticket.id, ticket.revision)
            cursor.execute(
                query + " ORDER BY id LIMIT 1", parameters,
            )
            row = cursor.fetchone()
            if row is None:
                return None
            identifier, revision, prompt = row
            # 版本和到期条件都参与更新，两个进程中最多只有一个能成功领取。
            cursor.execute(
                "UPDATE stepbot_background_tasks SET state = 'running', receiving = 0, "
                "revision = revision + 1, lease_until = TIMESTAMPADD(SECOND, %s, UTC_TIMESTAMP(6)) "
                f"WHERE workspace_key = %s AND id = %s AND revision = %s AND {_CLAIMABLE}",
                (_LEASE_SECONDS, self._workspace, identifier, revision),
            )
            return ClaimedTask(identifier, revision + 1, prompt) if cursor.rowcount == 1 else None

    def append(self, identifier: int, suffix: str, limit: int) -> bool:
        """追加说明并重新排队，确保已有线程的写回条件同时失效。"""
        with self._cursor() as cursor:
            cursor.execute(
                "UPDATE stepbot_background_tasks SET prompt = CONCAT(prompt, %s), "
                "revision = revision + 1, state = 'queued', receiving = 0, lease_until = NULL "
                "WHERE workspace_key = %s AND id = %s AND state IN ('queued', 'running') "
                "AND CHAR_LENGTH(prompt) <= %s",
                (suffix, self._workspace, identifier, limit - len(suffix)),
            )
            return cursor.rowcount == 1

    def cancel(self, identifier: int) -> bool:
        """取消排队中或运行中的任务，并清除当前租约。"""
        with self._cursor() as cursor:
            cursor.execute(
                "UPDATE stepbot_background_tasks SET state = 'cancelled', receiving = 0, lease_until = NULL "
                "WHERE workspace_key = %s AND id = %s AND state IN ('queued', 'running')",
                (self._workspace, identifier),
            )
            return cursor.rowcount == 1

    def requeue(self, task: ClaimedTask) -> None:
        """退出时释放已领取但尚未开始的任务，保留版本和问题。"""
        with self._cursor() as cursor:
            cursor.execute(
                "UPDATE stepbot_background_tasks SET state = 'queued', receiving = 0, lease_until = NULL "
                f"WHERE {_ACTIVE_CLAIM}", (self._workspace, task.id, task.revision),
            )

    def renew_lease(self, task: ClaimedTask) -> bool:
        """仅允许仍持有有效租约的线程延长截止时间。"""
        with self._cursor() as cursor:
            cursor.execute(
                "UPDATE stepbot_background_tasks SET lease_until = TIMESTAMPADD(SECOND, %s, UTC_TIMESTAMP(6)) "
                f"WHERE {_ACTIVE_CLAIM}",
                (_LEASE_SECONDS, self._workspace, task.id, task.revision),
            )
            return cursor.rowcount == 1

    def mark_receiving(self, task: ClaimedTask) -> None:
        """对仍持有效租约的任务标记已收到首个回复片段。"""
        with self._cursor() as cursor:
            cursor.execute(
                "UPDATE stepbot_background_tasks SET receiving = 1 "
                f"WHERE {_ACTIVE_CLAIM}",
                (self._workspace, task.id, task.revision),
            )

    def finish(self, task: ClaimedTask, state: str, outcome: str) -> bool:
        """只有当前有效租约可以保存回复或错误。"""
        with self._cursor() as cursor:
            cursor.execute(
                "UPDATE stepbot_background_tasks SET state = %s, outcome = %s, lease_until = NULL "
                f"WHERE {_ACTIVE_CLAIM}",
                (state, outcome, self._workspace, task.id, task.revision),
            )
            return cursor.rowcount == 1
