"""在 MySQL 中保存跨会话使用的用户偏好。"""

from collections.abc import Callable
from contextlib import AbstractContextManager

from mysql.connector.abstracts import MySQLCursorAbstract

from .session import SessionError
from .tool_safety import terminal_text


MAX_MEMORY_LENGTH = 500
MAX_CONTEXT_MEMORIES = 20
MEMORY_PAGE_SIZE = 20
MAX_MEMORY_ID = 2**64 - 1
MEMORY_USAGE = (
    "用法：/memory [list [页码]]、/memory search 关键词、"
    "/memory update ID 新内容、/memory delete ID"
)


def parse_memory_command(command: str) -> tuple[str, str] | None:
    """识别本地记忆命令，保留命令后包含空格的文字。"""
    words = command.split(maxsplit=1)
    if not words or words[0] not in ("/remember", "/memory"):
        return None
    return words[0], words[1].strip() if len(words) == 2 else ""


def _validate_preference(preference: str) -> str:
    preference = preference.strip()
    if not preference:
        raise SessionError("长期记忆内容不能为空。")
    if len(preference) > MAX_MEMORY_LENGTH:
        raise SessionError(f"一条长期记忆最多支持 {MAX_MEMORY_LENGTH} 个字符。")
    return preference


def _positive_number(text: str, maximum: int) -> int | None:
    if len(text) > 20 or not text.isascii() or not text.isdecimal():
        return None
    number = int(text)
    return number if 1 <= number <= maximum else None


def _format_entries(entries: list[tuple[int, str]], title: str) -> str:
    if not entries:
        return f"{title}：无记录。"
    lines = [title]
    for memory_id, content in entries:
        preview = terminal_text(content).replace("\n", "\n    ")
        lines.append(f"[{memory_id}] {preview}")
    return "\n".join(lines)


def manage_memories(store: "MemoryStore", arguments: str) -> str:
    """分派 /memory 子命令并生成供终端显示的结果。"""
    words = arguments.split(maxsplit=1)
    action = words[0] if words else "list"
    argument = words[1].strip() if len(words) == 2 else ""
    if action == "list":
        page = _positive_number(argument or "1", MAX_MEMORY_ID // MEMORY_PAGE_SIZE + 1)
        if page is None:
            raise SessionError("用法：/memory list [页码]，页码从 1 开始。")
        entries = store.list_entries(page)
        result = _format_entries(entries[:MEMORY_PAGE_SIZE], f"长期记忆 · 第 {page} 页")
        if len(entries) > MEMORY_PAGE_SIZE:
            result += f"\n下一页：/memory list {page + 1}"
        return result
    if action == "search":
        if not argument or len(argument) > MAX_MEMORY_LENGTH:
            raise SessionError(f"用法：/memory search 关键词，最多 {MAX_MEMORY_LENGTH} 个字符。")
        entries = store.search(argument)
        result = _format_entries(entries[:MEMORY_PAGE_SIZE], "长期记忆搜索结果")
        if len(entries) > MEMORY_PAGE_SIZE:
            result += "\n仅显示最新的 20 条匹配记录。"
        return result
    if action in ("update", "delete"):
        fields = argument.split(maxsplit=1)
        memory_id = _positive_number(fields[0], MAX_MEMORY_ID) if fields else None
        if action == "update":
            if memory_id is None or len(fields) != 2:
                raise SessionError("用法：/memory update ID 新内容")
            if store.update(memory_id, fields[1]):
                return f"已更新长期记忆 [{memory_id}]。"
        else:
            if memory_id is None or len(fields) != 1:
                raise SessionError("用法：/memory delete ID")
            if store.delete(memory_id):
                return f"已删除长期记忆 [{memory_id}]。"
        return f"找不到长期记忆 [{memory_id}]。"
    raise SessionError(MEMORY_USAGE)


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
