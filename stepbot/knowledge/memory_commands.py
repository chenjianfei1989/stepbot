"""解析长期记忆命令并生成终端显示结果。"""

from ..session import SessionError
from ..tool_safety import terminal_text
from .memory import MAX_MEMORY_LENGTH, MEMORY_PAGE_SIZE, MemoryStore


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


def _positive_number(text: str, maximum: int) -> int | None:
    """解析记忆记录编号或页码，拒绝超出范围的输入。"""
    if len(text) > 20 or not text.isascii() or not text.isdecimal():
        return None
    number = int(text)
    return number if 1 <= number <= maximum else None


def _format_entries(entries: list[tuple[int, str]], title: str) -> str:
    """把记忆编号和偏好内容整理成终端列表。"""
    if not entries:
        return f"{title}：无记录。"
    lines = [title]
    for memory_id, content in entries:
        preview = terminal_text(content).replace("\n", "\n    ")
        lines.append(f"[{memory_id}] {preview}")
    return "\n".join(lines)


def manage_memories(store: MemoryStore, arguments: str) -> str:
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
