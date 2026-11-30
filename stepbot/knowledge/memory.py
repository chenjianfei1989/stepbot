"""在 MySQL 中保存跨会话使用的用户偏好。"""

from collections.abc import Callable
from contextlib import AbstractContextManager

from mysql.connector.abstracts import MySQLCursorAbstract

from ..session import SessionError


MAX_MEMORY_LENGTH = 500
MAX_CONTEXT_MEMORIES = 20
MEMORY_PAGE_SIZE = 20


def _validate_preference(preference: str) -> str:
    """清理偏好文字，并检查内容是否为空或超长。"""
    preference = preference.strip()
    if not preference:
        raise SessionError("长期记忆内容不能为空。")
    if len(preference) > MAX_MEMORY_LENGTH:
        raise SessionError(f"一条长期记忆最多支持 {MAX_MEMORY_LENGTH} 个字符。")
    return preference


class MemoryStore:
    """把显式保存的偏好与会话问答分开存储。"""

    def __init__(self, open_cursor: Callable[[], AbstractContextManager[MySQLCursorAbstract]]) -> None:
        """保存数据库游标工厂，并创建长期记忆表。"""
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
        preference = _validate_preference(preference)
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

    def list_entries(self, page: int) -> list[tuple[int, str]]:
        """按录入顺序倒序分页，多取一行供调用方判断是否还有下一页。"""
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT id, content FROM stepbot_memories ORDER BY id DESC LIMIT %s OFFSET %s",
                (MEMORY_PAGE_SIZE + 1, (page - 1) * MEMORY_PAGE_SIZE),
            )
            return [(memory_id, content) for memory_id, content in cursor]

    def search(self, keyword: str) -> list[tuple[int, str]]:
        """按字面子串查询偏好，返回最近的匹配记录。"""
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT id, content FROM stepbot_memories WHERE LOCATE(%s, content) > 0 ORDER BY id DESC LIMIT %s",
                (keyword, MEMORY_PAGE_SIZE + 1),
            )
            return [(memory_id, content) for memory_id, content in cursor]

    def update(self, memory_id: int, preference: str) -> bool:
        """更新指定偏好，同样的文本也视为一次成功更新。"""
        preference = _validate_preference(preference)
        with self._cursor() as cursor:
            cursor.execute("UPDATE stepbot_memories SET content = %s WHERE id = %s", (preference, memory_id))
            if cursor.rowcount:
                return True
            # MySQL 对未变化的内容也可能返回 0 行，检查该 ID 是否存在。
            cursor.execute("SELECT 1 FROM stepbot_memories WHERE id = %s", (memory_id,))
            return cursor.fetchone() is not None

    def delete(self, memory_id: int) -> bool:
        """按 ID 删除一项偏好，返回是否删除到记录。"""
        with self._cursor() as cursor:
            cursor.execute("DELETE FROM stepbot_memories WHERE id = %s", (memory_id,))
            return cursor.rowcount == 1
