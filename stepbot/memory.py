"""在 MySQL 中保存跨会话使用的用户偏好。"""

from collections.abc import Callable
from contextlib import AbstractContextManager

from mysql.connector.abstracts import MySQLCursorAbstract

from .session import SessionError


MAX_MEMORY_LENGTH = 500
MAX_CONTEXT_MEMORIES = 20


def parse_remember_command(command: str) -> str | None:
    """识别 /remember 并取出偏好文字，未提供文字时返回空字符串。"""
    words = command.split(maxsplit=1)
    if not words or words[0] != "/remember":
        return None
    return words[1].strip() if len(words) == 2 else ""


class MemoryStore:
    """把显式保存的偏好与会话问答分开存储。"""

    def __init__(self, open_cursor: Callable[[], AbstractContextManager[MySQLCursorAbstract]]) -> None:
        self._cursor = open_cursor
        with self._cursor() as cursor:
            cursor.execute(
                f"""
                CREATE TABLE IF NOT EXISTS stepbot_memories (
                    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY COMMENT '记忆唯一标识，按录入顺序递增',
                    content VARCHAR({MAX_MEMORY_LENGTH}) NOT NULL COMMENT '用户通过 /remember 显式保存的偏好'
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='StepBot 跨会话使用的长期记忆'
                """
            )

    def save(self, preference: str) -> None:
        """校验文本后写入一项偏好。"""
        preference = preference.strip()
        if not preference:
            raise SessionError("用法：/remember 偏好内容")
        if len(preference) > MAX_MEMORY_LENGTH:
            raise SessionError(f"一条长期记忆最多支持 {MAX_MEMORY_LENGTH} 个字符。")
        with self._cursor() as cursor:
            cursor.execute("INSERT INTO stepbot_memories (content) VALUES (%s)", (preference,))

    def recent_preferences(self) -> list[str]:
        """读取供本轮使用的最近偏好，最新录入的排在前面。"""
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT content FROM stepbot_memories ORDER BY id DESC LIMIT %s",
                (MAX_CONTEXT_MEMORIES,),
            )
            return [content for (content,) in cursor]
