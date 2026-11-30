"""在 MySQL 保存会话 ID 和完整问答，供下次启动时恢复。"""

from collections.abc import Iterator
from contextlib import closing, contextmanager
from uuid import uuid4

import mysql.connector
from mysql.connector.abstracts import MySQLCursorAbstract
from mysql.connector.errorcode import ER_ACCESS_DENIED_ERROR, ER_BAD_DB_ERROR, ER_DUP_ENTRY

from .config import ConfigError, DB_DEFAULTS, parse_db_port, read_settings
from .credentials import DB_PASSWORD_SETTING
from .model import ChatMessage

class SessionError(Exception):
    """可在终端显示的会话存储错误。"""


class SessionStore:
    """管理 MySQL 中的会话和问答轮次。"""

    def __init__(self) -> None:
        """读取 MySQL 配置、检查连接条件，并初始化会话与问答表。"""
        try:
            settings = read_settings(DB_DEFAULTS)
            self._port = parse_db_port(settings["STEPBOT_DB_PORT"])
        except ConfigError as error:
            raise SessionError(str(error)) from None

        self._host = settings["STEPBOT_DB_HOST"].strip()
        self._database = settings["STEPBOT_DB_NAME"].strip()
        self._user = settings["STEPBOT_DB_USER"].strip()
        self._password = settings[DB_PASSWORD_SETTING]
        if not self._host or not self._database or not self._user:
            raise SessionError("请检查 .env 中的 STEPBOT_DB_HOST、STEPBOT_DB_NAME 和 STEPBOT_DB_USER。")
        with self.cursor() as cursor:
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS stepbot_sessions (
                    id CHAR(32) CHARACTER SET ascii COLLATE ascii_bin
                        PRIMARY KEY COMMENT '会话唯一标识，启动时显示，用于恢复会话'
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='StepBot 本地会话'
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS stepbot_turns (
                    session_id CHAR(32) CHARACTER SET ascii COLLATE ascii_bin
                        NOT NULL COMMENT '所属会话的唯一标识',
                    turn_number INT UNSIGNED NOT NULL COMMENT '会话内的问答轮次，从 1 开始',
                    user_text LONGTEXT NOT NULL COMMENT '本轮用户输入的原始消息',
                    assistant_text LONGTEXT NOT NULL COMMENT '本轮模型返回的文本回复',
                    PRIMARY KEY (session_id, turn_number),
                    FOREIGN KEY (session_id) REFERENCES stepbot_sessions (id)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='StepBot 已完成的对话轮次'
                """
            )

    @contextmanager
    def cursor(self) -> Iterator[MySQLCursorAbstract]:
        """提供 MySQL 游标，离开 with 语句块时关闭游标和连接。"""
        try:
            connection = mysql.connector.connect(
                host=self._host,
                port=self._port,
                database=self._database,
                user=self._user,
                password=self._password,
                charset="utf8mb4",
                autocommit=True,
                connection_timeout=5,
                read_timeout=5,
                write_timeout=5,
            )
            # 两个上下文按相反顺序退出，先关闭游标，再关闭连接。
            with closing(connection), closing(connection.cursor(buffered=True)) as cursor:
                yield cursor
        except mysql.connector.Error as error:
            if error.errno == ER_ACCESS_DENIED_ERROR:
                raise SessionError("MySQL 登录失败，请检查数据库账号和当前配置来源中的密码。") from None
            if error.errno == ER_BAD_DB_ERROR:
                raise SessionError("MySQL 数据库不存在，请先创建 STEPBOT_DB_NAME 指定的数据库。") from None
            raise SessionError(f"无法读写 MySQL 会话数据库（错误 {error.errno}），请检查连接和权限。") from None

    def create(self) -> str:
        """保存一个空会话并返回其 ID。"""
        session_id = uuid4().hex
        with self.cursor() as cursor:
            cursor.execute("INSERT INTO stepbot_sessions (id) VALUES (%s)", (session_id,))
        return session_id

    def load(self, session_id: str) -> list[ChatMessage]:
        """按轮次读取问答，每轮还原成用户和助手两条消息。"""
        with self.cursor() as cursor:
            cursor.execute("SELECT id FROM stepbot_sessions WHERE id = %s", (session_id,))
            if cursor.fetchone() is None:
                raise SessionError("找不到该会话，请检查会话 ID。")

            history: list[ChatMessage] = []
            cursor.execute(
                """
                SELECT user_text, assistant_text FROM stepbot_turns
                WHERE session_id = %s ORDER BY turn_number
                """,
                (session_id,),
            )
            for user_text, assistant_text in cursor:
                history.extend(
                    (
                        {"role": "user", "content": user_text},
                        {"role": "assistant", "content": assistant_text},
                    )
                )
        return history

    def append_turn(
        self, session_id: str, turn_number: int, user_text: str, assistant_text: str
    ) -> None:
        """将问题和完整回复写入同一条记录，重复的会话轮次会报错。"""
        with self.cursor() as cursor:
            try:
                cursor.execute(
                    """
                    INSERT INTO stepbot_turns (session_id, turn_number, user_text, assistant_text)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (session_id, turn_number, user_text, assistant_text),
                )
            except mysql.connector.IntegrityError as error:
                if error.errno == ER_DUP_ENTRY:
                    raise SessionError("该会话已在另一个进程中更新，请退出后重新恢复会话。") from None
                raise
