"""读取项目帮助、搜索资料并报告公开设置。"""

import json
from pathlib import Path

from .files import MAX_SEARCH_RESULTS, _read_utf8
from .types import Tool, ToolContext, ToolError
from .workspace import _is_direct_path


DOCS_ROOT = Path(__file__).resolve().parents[2] / "docs"


def _help_documents() -> dict[str, Path]:
    """列出 StepBot 自带 docs 根目录中的 Markdown 帮助文件。"""
    if not _is_direct_path(DOCS_ROOT):
        raise ToolError("无法访问 StepBot 自带的帮助文档。")
    return {
        path.name: path
        for path in sorted(DOCS_ROOT.glob("*.md"))
        if _is_direct_path(path) and path.is_file()
    }


def _read_docs(arguments: dict[str, object], _context: ToolContext) -> str:
    """列出帮助文件，或读取指定帮助的全文。"""
    if arguments.keys() - {"path"}:
        raise ToolError("只支持 path 参数。")
    documents = _help_documents()
    if "path" not in arguments:
        return json.dumps({"documents": list(documents)}, ensure_ascii=False)
    filename = arguments["path"]
    if not isinstance(filename, str) or filename not in documents:
        raise ToolError("找不到该帮助文件。可先调用 read_docs 列出可读取的文档。")
    return _read_utf8(documents[filename])


def _search_docs(arguments: dict[str, object], _context: ToolContext) -> str:
    """在帮助文档中搜索关键词，返回文件名、行号和摘要。"""
    query = arguments.get("query")
    if arguments.keys() != {"query"} or not isinstance(query, str) or not query.strip():
        raise ToolError("请提供非空的帮助搜索关键词 query。")
    matches = []
    keyword = query.strip().casefold()
    for name, path in _help_documents().items():
        for number, line in enumerate(_read_utf8(path).splitlines(), 1):
            offset = line.casefold().find(keyword)
            if offset >= 0:
                if len(matches) == MAX_SEARCH_RESULTS:
                    return json.dumps({"matches": matches, "truncated": True}, ensure_ascii=False)
                start = max(offset - 40, 0)
                matches.append({"path": name, "line": number, "text": line[start : start + 180]})
    return json.dumps({"matches": matches, "truncated": False}, ensure_ascii=False)


def _get_settings(
    arguments: dict[str, object], _context: ToolContext, *, settings: dict[str, object]
) -> str:
    """返回可公开的字段，例如模型名称、已启用的工具和请求超时。"""
    if arguments:
        raise ToolError("运行设置查询不接受参数。")
    return json.dumps(settings, ensure_ascii=False)


READ_DOCS = Tool(
    name="read_docs",
    description="列出 StepBot 自带的 Markdown 帮助文档，或通过文件名读取其中一份。",
    properties={"path": {"type": "string", "description": "省略时返回可读文档清单。"}},
    handler=_read_docs,
    optional_parameters=("path",),
    external_output=True,
)
SEARCH_DOCS = Tool(
    name="search_docs",
    description="搜索 StepBot 自带的帮助文档，返回匹配的文件名、行号和摘要。",
    properties={"query": {"type": "string"}},
    handler=_search_docs,
    external_output=True,
)
GET_SETTINGS_NAME = "get_settings"
