"""读取、查找和查询工作区文件。"""

import json
import os
from datetime import datetime
from fnmatch import fnmatch
from functools import partial
from pathlib import Path
from stat import S_ISREG

from . import workspace
from .types import Tool, ToolContext, ToolError
from .workspace import _is_direct_path, _is_private_path, _workspace_path


MAX_TEXT_BYTES = 64 * 1024
MAX_SCAN_ENTRIES = 2000
MAX_SEARCH_RESULTS = 50


def _read_text_bytes(target: Path) -> bytes:
    """读取普通文件的原始字节，超过 64 KiB 时报告错误。"""
    try:
        if not target.is_file():
            raise ToolError("在 StepBot 启动目录中找不到该文件，请检查相对路径是否包含所需子目录。")
        with target.open("rb") as stream:
            data = stream.read(MAX_TEXT_BYTES + 1)
    except (OSError, RuntimeError):
        raise ToolError("无法读取工作区文件，请检查路径和权限。") from None
    if len(data) > MAX_TEXT_BYTES:
        raise ToolError("单个文本文件最多支持 64 KiB。")
    return data


def _decode_utf8(data: bytes) -> str:
    """将 UTF-8 文件数据解码为普通文本。"""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ToolError("文件必须采用 UTF-8 编码。") from None
    if "\x00" in text:
        raise ToolError("文件必须是普通文本。")
    return text


def _read_utf8(target: Path) -> str:
    """读取受大小限制的文件内容，并按 UTF-8 解码。"""
    return _decode_utf8(_read_text_bytes(target))


def _read_text(arguments: dict[str, object], _context: ToolContext) -> str:
    """读取工作区的 UTF-8 文件全文，也可以按从 1 开始的行号截取文本。"""
    if arguments.keys() - {"path", "start_line", "end_line"}:
        raise ToolError("只支持 path、start_line 和 end_line 参数。")
    start = arguments.get("start_line", 1)
    end = arguments.get("end_line")
    if type(start) is not int or start < 1:
        raise ToolError("起始行必须是从 1 开始的整数。")
    if "end_line" in arguments and (type(end) is not int or end < start):
        raise ToolError("结束行必须是大于或等于起始行的整数。")
    text = _read_utf8(_workspace_path(arguments.get("path")))
    if "start_line" not in arguments and "end_line" not in arguments:
        return text
    lines = text.splitlines(keepends=True)
    if start > len(lines):
        raise ToolError("起始行超出文件行数。")
    # 用户行号从 1 开始，Python 索引从 0 开始。切片右端不包含在结果中，因此直接用 end 恰好包含用户指定的结束行。
    return "".join(lines[start - 1 : end])


def _find_files(
    arguments: dict[str, object], _context: ToolContext, *, search_text: bool
) -> str:
    """递归筛选文件名，按工具类型返回文件路径或文本匹配的行号。"""
    allowed = {"directory", "pattern", "query"} if search_text else {"directory", "pattern"}
    if arguments.keys() - allowed:
        raise ToolError("提供了不支持的搜索参数。")
    directory = _workspace_path(arguments.get("directory", "."))
    if not directory.is_dir():
        raise ToolError("在 StepBot 启动目录中找不到该子目录。")
    pattern = arguments.get("pattern", "*")
    if not isinstance(pattern, str) or not pattern.strip() or any(char in pattern for char in "/\\:"):
        raise ToolError("pattern 必须是文件名模式，例如 *.py。请用 directory 指定子目录。")
    query = arguments.get("query", "")
    if not isinstance(query, str) or (search_text and (not query or "\n" in query or "\r" in query)):
        raise ToolError("请输入单行的非空搜索文本。")

    matches: list[dict[str, str | int]] = []
    scanned = 0
    skipped = 0
    truncated = False
    for current, folders, files in os.walk(directory):
        current_path = Path(current)
        folders.sort(key=lambda name: (name.startswith(".") or name == "__pycache__", name))
        scanned += len(folders)
        if scanned >= MAX_SCAN_ENTRIES:
            truncated = True
            break
        # 用切片赋值修改原列表，让 os.walk 跳过被移除的目录。
        folders[:] = [
            name for name in folders
            if not _is_private_path(current_path / name) and _is_direct_path(current_path / name)
        ]
        for name in sorted(files):
            if scanned >= MAX_SCAN_ENTRIES or len(matches) >= MAX_SEARCH_RESULTS:
                truncated = True
                break
            scanned += 1
            if not fnmatch(name, pattern):
                continue
            target = current_path / name
            if _is_private_path(target) or not _is_direct_path(target) or not target.is_file():
                continue
            relative = target.relative_to(workspace.WORKSPACE_ROOT).as_posix()
            if not search_text:
                matches.append({"path": relative})
                continue
            try:
                text = _read_utf8(target)
            except ToolError:
                skipped += 1
                continue
            for number, line in enumerate(text.splitlines(), 1):
                if query in line:
                    if len(matches) >= MAX_SEARCH_RESULTS:
                        truncated = True
                        break
                    matches.append({"path": relative, "line": number})
            if truncated:
                break
        if truncated:
            break
    return json.dumps({"matches": matches, "truncated": truncated, "skipped": skipped}, ensure_ascii=False)


FileVersion = tuple[int, int, int, int, int]


def _file_version(path: Path) -> FileVersion | None:
    """读取用于识别文件的编号、大小和时间，以检查用户确认期间目标是否改变。"""
    try:
        info = path.stat()
    except FileNotFoundError:
        return None
    if not S_ISREG(info.st_mode):
        raise ToolError("只支持操作普通文件。")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _file_info(arguments: dict[str, object], _context: ToolContext) -> str:
    """查询文件的相对路径、大小和修改时间。"""
    if arguments.keys() != {"path"}:
        raise ToolError("请提供 path 参数。")
    target = _workspace_path(arguments["path"])
    try:
        version = _file_version(target)
    except OSError:
        raise ToolError("无法查询工作区文件信息。") from None
    if version is None:
        raise ToolError("在 StepBot 启动目录中找不到该文件。")
    return json.dumps({
        "path": target.relative_to(workspace.WORKSPACE_ROOT).as_posix(),
        "size_bytes": version[2],
        "modified_at": datetime.fromtimestamp(version[3] / 1_000_000_000).astimezone().isoformat(),
    }, ensure_ascii=False)


READ_TEXT = Tool(
    name="read_text_file",
    description=(
        "读取 StepBot 启动目录及其子目录中的 UTF-8 文本。path 使用相对于启动目录的路径，例如 stepbot/conversation/chat.py。"
        "可指定从 1 开始且含结束行的行范围。若找不到文件，请告知用户检查相对路径。"
    ),
    properties={
        "path": {"type": "string", "description": "相对于 StepBot 启动目录的文件路径。"},
        "start_line": {"type": "integer", "minimum": 1},
        "end_line": {"type": "integer", "minimum": 1},
    },
    handler=_read_text,
    optional_parameters=("start_line", "end_line"),
    external_output=True,
)
SEARCH_SCOPE = {
    "directory": {"type": "string", "description": "相对于启动目录的子目录，默认当前目录。"},
    "pattern": {"type": "string", "description": "文件名通配模式，例如 *.py，默认匹配所有文件名。"},
}
LIST_FILES = Tool(
    name="list_files",
    description="递归列出启动目录或指定子目录中的文件，返回相对于启动目录的路径。",
    properties=SEARCH_SCOPE,
    handler=partial(_find_files, search_text=False),
    optional_parameters=("directory", "pattern"),
    external_output=True,
)
SEARCH_TEXT = Tool(
    name="search_text",
    description="递归搜索 UTF-8 文本中的字面字符串，区分大小写，返回相对路径和匹配的行号。",
    properties={**SEARCH_SCOPE, "query": {"type": "string"}},
    handler=partial(_find_files, search_text=True),
    optional_parameters=("directory", "pattern"),
    external_output=True,
)
FILE_INFO = Tool(
    name="file_info",
    description="查询启动目录内普通文件的路径、大小和修改时间。",
    properties={"path": {"type": "string"}},
    handler=_file_info,
    external_output=True,
)
