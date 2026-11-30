"""解析本地文档命令，导入工作区文件并显示索引结果。"""

from pathlib import Path

from ...session import SessionError
from ...tool_safety import terminal_text
from ...tools.files import _read_utf8
from ...tools.types import ToolError
from ...tools.workspace import _workspace_path
from ...tools import workspace
from .index import DOCUMENT_PAGE_SIZE, DocumentIndex


def parse_document_command(command: str) -> tuple[str, str] | None:
    """识别 /docs 并保留路径或问题中包含的空格。"""
    words = command.split(maxsplit=2)
    if not words or words[0] != "/docs":
        return None
    return (words[1] if len(words) >= 2 else "list", words[2].strip() if len(words) >= 3 else "")


def _read_document(path: str) -> tuple[str, str]:
    """沿用工作区路径与 UTF-8 读取限制，只接受文本和 Markdown。"""
    if Path(path).suffix.lower() not in (".txt", ".md"):
        raise SessionError("用法：/docs import 文件路径，支持工作区内的 .txt 和 .md。")
    try:
        target = _workspace_path(path)
        if target.suffix.lower() not in (".txt", ".md"):
            raise SessionError("仅支持 .txt 和 .md 文档。")
        return target.relative_to(workspace.WORKSPACE_ROOT).as_posix(), _read_utf8(target)
    except ToolError as error:
        raise SessionError(str(error)) from None


def _positive_number(text: str) -> int | None:
    """把文档编号或页码解析成有效的正整数。"""
    if len(text) > 20 or not text.isascii() or not text.isdecimal():
        return None
    number = int(text)
    return number if 1 <= number < 2**64 else None


def manage_documents(index: DocumentIndex, action: str, argument: str) -> str:
    """在终端导入、列出或删除索引。"""
    if action == "import":
        source, text = _read_document(argument)
        document_id, chunk_count = index.import_document(source, text)
        return f"已导入文档 [{document_id}] {terminal_text(source)}，共 {chunk_count} 个片段。"
    if action == "list":
        page = _positive_number(argument or "1")
        if page is None or (page - 1) * DOCUMENT_PAGE_SIZE >= 2**64:
            raise SessionError("用法：/docs list [页码]，页码从 1 开始。")
        documents = index.list_documents(page)
        if not documents:
            return f"文档索引 · 第 {page} 页：无记录。"
        lines = [f"文档索引 · 第 {page} 页"]
        lines.extend(f"[{document_id}] {terminal_text(source)}" for document_id, source in documents[:DOCUMENT_PAGE_SIZE])
        if len(documents) > DOCUMENT_PAGE_SIZE:
            lines.append(f"下一页：/docs list {page + 1}")
        return "\n".join(lines)
    if action == "delete":
        document_id = _positive_number(argument)
        if document_id is None:
            raise SessionError("用法：/docs delete ID")
        if index.delete_document(document_id):
            return f"已删除文档索引 [{document_id}]。"
        return f"找不到文档索引 [{document_id}]。"
    raise SessionError("用法：/docs import 文件路径、/docs list [页码]、/docs ask 问题、/docs delete ID")
