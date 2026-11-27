"""预览并执行工作区中的写入、补丁、移动和删除。"""

import json
import os
from codecs import BOM_UTF8
from difflib import unified_diff
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import workspace
from .files import MAX_TEXT_BYTES, FileVersion, _decode_utf8, _file_version, _read_text_bytes
from .types import Tool, ToolContext, ToolError, ToolProposal, _confirm_tool
from .workspace import _workspace_path


def _write_text(arguments: dict[str, object], context: ToolContext) -> str:
    """预览目标路径和完整文本，等用户确认后再创建或覆盖文件。"""
    content = arguments.get("content")
    if arguments.keys() != {"path", "content"} or not isinstance(content, str) or "\x00" in content:
        raise ToolError("请提供 path 和普通文本 content。")
    try:
        data = content.encode("utf-8")
    except UnicodeEncodeError:
        raise ToolError("待写入内容必须能编码为 UTF-8。") from None
    if len(data) > MAX_TEXT_BYTES:
        raise ToolError("单次写入最多支持 64 KiB。")
    target = _workspace_path(arguments["path"])
    try:
        if not target.parent.is_dir():
            raise ToolError("目标文件的父目录不存在。")
        version = _file_version(target)
        action = "覆盖文件" if version is not None else "创建文件"
        _confirm_tool(context, ToolProposal(
            action, f"目标：{target}\n内容（JSON 字符串）\n{json.dumps(content, ensure_ascii=False)}"
        ))
    except OSError:
        raise ToolError("无法检查目标文件，请检查目录和权限。") from None
    _replace_text_file(arguments["path"], target, data, version)
    return f"已写入 {target.relative_to(workspace.WORKSPACE_ROOT).as_posix()}（{len(data)} 字节）。"


def _replace_text_file(path: object, target: Path, data: bytes, version: FileVersion | None) -> None:
    """先把内容写入临时文件，再核对目标状态并写到目标路径。"""
    temporary = None
    try:
        if _workspace_path(path) != target or _file_version(target) != version:
            raise ToolError("目标在确认期间发生变化，请重新发起操作。")
        with NamedTemporaryFile(dir=target.parent, prefix=".stepbot-write-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
        if _workspace_path(path) != target or _file_version(target) != version:
            raise ToolError("目标在确认期间发生变化，请重新发起操作。")
        if version is None:
            # 确认后若已有其他操作创建了同名文件，这一步会报错，保护已有文件。
            os.link(temporary, target)
        else:
            temporary.replace(target)
    except OSError:
        raise ToolError("无法写入目标文件，请检查目录、文件状态和权限。") from None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _patch_preview(before: str, after: str, filename: str) -> str:
    """生成带加减行的补丁预览，并标明文件末尾缺少换行的情况。"""
    diff = unified_diff(
        before.splitlines(keepends=True), after.splitlines(keepends=True),
        fromfile=f"a/{filename}", tofile=f"b/{filename}",
    )
    lines = []
    for line in diff:
        text = line.rstrip("\r\n")
        lines.append("".join(
            char if char.isprintable() or char == "\t" else f"\\u{ord(char):04x}" for char in text
        ))
        if not line.endswith(("\n", "\r")):
            lines.append("\\ 文件末尾无换行")
    return "\n".join(lines)


def _patch_text(arguments: dict[str, object], context: ToolContext) -> str:
    """找到唯一一处旧文本，展示修改差异，经确认后写回文件。"""
    old, new = arguments.get("old_text"), arguments.get("new_text")
    if (
        arguments.keys() != {"path", "old_text", "new_text"}
        or not isinstance(old, str) or not old
        or not isinstance(new, str) or "\x00" in new
    ):
        raise ToolError("请提供 path、非空的 old_text 和普通文本 new_text。")
    path = arguments["path"]
    target = _workspace_path(path)
    try:
        version = _file_version(target)
    except OSError:
        raise ToolError("无法检查补丁目标文件。") from None
    if version is None:
        raise ToolError("补丁目标文件不存在。")
    original = _read_text_bytes(target)
    text = _decode_utf8(original)
    if "\r\n" in text and "\n" not in text.replace("\r\n", ""):
        old = old.replace("\r\n", "\n").replace("\n", "\r\n")
        new = new.replace("\r\n", "\n").replace("\n", "\r\n")
    match = text.find(old)
    # 从首个匹配位置往后移一格再查找，这样也能发现重叠的匹配。
    if match < 0 or text.find(old, match + 1) >= 0:
        raise ToolError("补丁冲突：旧文本不存在或匹配多处，请提供能唯一定位的原文。")
    if old == new:
        raise ToolError("补丁内容与原文相同。")
    updated = text[:match] + new + text[match + len(old):]
    try:
        data = updated.encode("utf-8-sig" if original.startswith(BOM_UTF8) else "utf-8")
    except UnicodeEncodeError:
        raise ToolError("补丁内容必须能编码为 UTF-8。") from None
    if len(data) > MAX_TEXT_BYTES:
        raise ToolError("修改后的文本不得超过 64 KiB。")
    relative = target.relative_to(workspace.WORKSPACE_ROOT).as_posix()
    _confirm_tool(context, ToolProposal("应用补丁", f"目标：{target}\n{_patch_preview(text, updated, relative)}"))
    _replace_text_file(path, target, data, version)
    return f"已应用补丁：{relative}。"


def _move_file(arguments: dict[str, object], context: ToolContext) -> str:
    """移动工作区文件，目标位置存在时保留双方文件。"""
    if arguments.keys() != {"path", "destination"}:
        raise ToolError("请提供源路径 path 和目标路径 destination。")
    source = _workspace_path(arguments["path"])
    destination = _workspace_path(arguments["destination"])
    try:
        version = _file_version(source)
        if version is None:
            raise ToolError("找不到需要移动的源文件。")
        if not destination.parent.is_dir() or destination.exists():
            raise ToolError("目标父目录必须已存在，且目标文件名不能被占用。")
        _confirm_tool(context, ToolProposal("移动文件", f"源：{source}\n目标：{destination}"))
        if (
            _workspace_path(arguments["path"]) != source
            or _workspace_path(arguments["destination"]) != destination
            or _file_version(source) != version
        ):
            raise ToolError("文件路径或内容在确认期间发生变化，请重新发起操作。")
        if os.name == "nt":
            source.rename(destination)
        else:
            os.link(source, destination)
            try:
                source.unlink()
            except OSError:
                if source.exists() and destination.samefile(source):
                    destination.unlink()
                raise
    except OSError:
        raise ToolError("无法移动文件，请检查目录、权限和目标文件名。") from None
    return f"已移动到 {destination}"


def _delete_file(arguments: dict[str, object], context: ToolContext) -> str:
    """在用户确认后删除指定的工作区文件。"""
    if arguments.keys() != {"path"}:
        raise ToolError("请提供 path 参数。")
    target = _workspace_path(arguments["path"])
    try:
        version = _file_version(target)
        if version is None:
            raise ToolError("找不到需要删除的文件。")
        _confirm_tool(context, ToolProposal("永久删除文件", f"目标：{target}"))
        if _workspace_path(arguments["path"]) != target or _file_version(target) != version:
            raise ToolError("文件路径或内容在确认期间发生变化，请重新发起操作。")
        target.unlink()
    except OSError:
        raise ToolError("无法删除文件，请检查文件状态和权限。") from None
    return f"已删除 {target}"


WRITE_TEXT = Tool(
    name="write_text_file",
    description="请求用户确认后，在启动目录内创建或覆盖 UTF-8 文本文件。请提供相对路径及完整内容。",
    properties={"path": {"type": "string"}, "content": {"type": "string"}},
    handler=_write_text,
    max_argument_chars=6 * MAX_TEXT_BYTES + 512,
    previews_before_execution=True,
)
PATCH_TEXT = Tool(
    name="patch_text_file",
    description="在现有 UTF-8 文件中替换一处唯一匹配的原文，预览差异并经用户确认后保存。使用相对路径。",
    properties={
        "path": {"type": "string"},
        "old_text": {"type": "string", "description": "能唯一定位改动的原文，包含所需上下文。"},
        "new_text": {"type": "string", "description": "替换后的完整文本；空字符串表示移除原文。"},
    },
    handler=_patch_text,
    max_argument_chars=12 * MAX_TEXT_BYTES + 512,
    previews_before_execution=True,
)
MOVE_FILE = Tool(
    name="move_file",
    description="经用户确认后移动启动目录里的普通文件。源和目标均使用相对路径。",
    properties={"path": {"type": "string"}, "destination": {"type": "string"}},
    handler=_move_file,
    previews_before_execution=True,
)
DELETE_FILE = Tool(
    name="delete_file",
    description="经用户确认后永久删除启动目录里的一个普通文件。使用相对路径。",
    properties={"path": {"type": "string"}},
    handler=_delete_file,
    previews_before_execution=True,
)
