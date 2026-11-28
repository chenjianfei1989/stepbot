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


class TaskStore:
    """查询按工作区隔离，后台线程只领取当前配置的任务。"""

    def __init__(
        self, open_cursor: Callable[[], AbstractContextManager[MySQLCursorAbstract]], workspace: Path,
    ) -> None:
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
                    revision BIGINT UNSIGNED NOT NULL DEFAULT 0 COMMENT '追加说明后递增的版本号',
                    KEY idx_background_tasks_queue (workspace_key, state, id)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='StepBot 工作区后台问答任务'
                """
            )
            self._ensure_revision(cursor)

    @staticmethod
    def _ensure_revision(cursor: MySQLCursorAbstract) -> None:
        """给上一阶段创建的任务表补充版本字段，已有记录默认使用第 0 版。"""
        cursor.execute("SHOW COLUMNS FROM stepbot_background_tasks LIKE 'revision'")
        if cursor.fetchone() is not None:
            return
        try:
            cursor.execute(
                "ALTER TABLE stepbot_background_tasks ADD COLUMN "
                "revision BIGINT UNSIGNED NOT NULL DEFAULT 0 COMMENT '追加说明后递增的版本号'"
            )
        except Error as error:
            # 两个进程同时启动时，另一个进程可能刚刚添加了同一列。
            if error.errno != ER_DUP_FIELDNAME:
                raise

    def add(self, profile: str, prompt: str) -> int:
        with self._cursor() as cursor:
            cursor.execute(
                "INSERT INTO stepbot_background_tasks (workspace_key, profile, prompt) VALUES (%s, %s, %s)",
                (self._workspace, profile, prompt),
            )
            return cursor.lastrowid

    def recent(self) -> tuple[Task, ...]:
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT id, profile, state, receiving, SUBSTRING(prompt, 1, 60) FROM stepbot_background_tasks "
                "WHERE workspace_key = %s ORDER BY id DESC LIMIT 20", (self._workspace,),
            )
            return tuple(Task(*row) for row in cursor)

    def get(self, identifier: int) -> Task:
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT id, profile, state, receiving, prompt, outcome FROM stepbot_background_tasks "
                "WHERE workspace_key = %s AND id = %s", (self._workspace, identifier),
            )
            row = cursor.fetchone()
        if row is None:
            raise SessionError(f"找不到后台任务 T{identifier}。")
        return Task(*row)

    def claim(self, profile: str) -> ClaimedTask | None:
        """两个进程同时选中一条任务时，只有成功更新排队状态的进程能执行。"""
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT id, revision, prompt FROM stepbot_background_tasks "
                "WHERE workspace_key = %s AND profile = %s AND state = 'queued' ORDER BY id LIMIT 1",
                (self._workspace, profile),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            task = ClaimedTask(*row)
            cursor.execute(
                "UPDATE stepbot_background_tasks SET state = 'running' "
                "WHERE workspace_key = %s AND id = %s AND revision = %s AND state = 'queued'",
                (self._workspace, task.id, task.revision),
            )
            return task if cursor.rowcount == 1 else None

    def append(self, identifier: int, suffix: str, limit: int) -> bool:
        """追加说明并重新排队，确保已有线程的写回条件同时失效。"""
        with self._cursor() as cursor:
            cursor.execute(
                "UPDATE stepbot_background_tasks SET prompt = CONCAT(prompt, %s), "
                "revision = revision + 1, state = 'queued', receiving = 0 "
                "WHERE workspace_key = %s AND id = %s AND state IN ('queued', 'running') "
                "AND CHAR_LENGTH(prompt) <= %s",
                (suffix, self._workspace, identifier, limit - len(suffix)),
            )
            return cursor.rowcount == 1

    def cancel(self, identifier: int) -> bool:
        with self._cursor() as cursor:
            cursor.execute(
                "UPDATE stepbot_background_tasks SET state = 'cancelled', receiving = 0 "
                "WHERE workspace_key = %s AND id = %s AND state IN ('queued', 'running')",
                (self._workspace, identifier),
            )
            return cursor.rowcount == 1

    def is_current(self, task: ClaimedTask) -> bool:
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM stepbot_background_tasks "
                "WHERE workspace_key = %s AND id = %s AND revision = %s AND state = 'running'",
                (self._workspace, task.id, task.revision),
            )
            return cursor.fetchone() is not None

    def mark_receiving(self, task: ClaimedTask) -> None:
        with self._cursor() as cursor:
            cursor.execute(
                "UPDATE stepbot_background_tasks SET receiving = 1 "
                "WHERE workspace_key = %s AND id = %s AND revision = %s AND state = 'running'",
                (self._workspace, task.id, task.revision),
            )

    def finish(self, task: ClaimedTask, state: str, outcome: str) -> None:
        """任务取消或换版后，旧线程保存的回复和错误都会被忽略。"""
        with self._cursor() as cursor:
            cursor.execute(
                "UPDATE stepbot_background_tasks SET state = %s, outcome = %s "
                "WHERE workspace_key = %s AND id = %s AND revision = %s AND state = 'running'",
                (state, outcome, self._workspace, task.id, task.revision),
            )
