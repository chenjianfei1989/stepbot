"""加载已启用的内置工具，校验模型参数并执行对应的操作。"""

import json
import os
import re
import sys
from codecs import BOM_UTF8
from stat import S_ISREG
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal, localcontext
from difflib import unified_diff
from fnmatch import fnmatch
from functools import partial
from operator import add, mul, sub, truediv
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import sleep
from uuid import uuid4

from .config import (
    CALCULATOR_SETTING,
    DATETIME_SETTING,
    DEFAULT_PROFILE,
    HELP_TOOLS_SETTING,
    MANAGE_FILES_SETTING,
    PATCH_FILE_SETTING,
    PYTHON_SETTING,
    READ_FILE_SETTING,
    SEARCH_FILES_SETTING,
    SHELL_SETTING,
    TOOL_DEFAULTS,
    TOOL_SCRIPT_SETTING,
    WAIT_MAX_SETTING,
    WAIT_SETTING,
    WRITE_FILE_SETTING,
    model_config_names,
    parse_tool_permission,
    parse_wait_limit,
    read_settings,
)
from .credentials import VAULT_DIR
from .execution import DEFAULT_OUTPUT_BYTES, DEFAULT_TIMEOUT_SECONDS, ExecutionError, run_process
from .model import REQUEST_TIMEOUT, ToolCall
from .tool_safety import EXTERNAL_APPROVAL_NOTICE, terminal_text
from .tool_script import MAX_SCRIPT_ARGUMENT_CHARS, MAX_SCRIPT_STEPS, ToolScriptError, run_tool_script

OPERATIONS = {"add": add, "subtract": sub, "multiply": mul, "divide": truediv}
# 文件工具使用启动时的工作目录，内置帮助使用项目自带的 docs 目录。
WORKSPACE_ROOT = Path.cwd().resolve()
DOCS_ROOT = Path(__file__).resolve().parent.parent / "docs"
MAX_TEXT_BYTES = 64 * 1024
MAX_SCAN_ENTRIES = 2000
MAX_SEARCH_RESULTS = 50
PYTHON_RUNS_DIR = ".stepbot-runs"
MAX_PYTHON_CODE_BYTES = 8 * 1024
MAX_PYTHON_OUTPUT_ENTRIES = 20
APPROVAL_REQUIRED = "此操作需要在普通命令行或终端界面确认。"
TEST_COMMANDS = {
    "python -m unittest discover -s tests": ("unittest", "discover", "-s", "tests"),
    "python -m pytest": ("pytest",),
}


class ToolError(Exception):
    """向模型返回的工具名称、参数或运算错误。"""


@dataclass(frozen=True)
class ToolProposal:
    """需要用户确认的工具操作及其预览。"""

    action: str
    preview_text: str

    def preview(self) -> str:
        return terminal_text(f"{self.action}\n{self.preview_text}")


@dataclass(frozen=True)
class ToolContext:
    """提供等待、确认、中止检查和本轮调用额度。"""

    wait: Callable[[int], None]
    approve_tool: Callable[[ToolProposal], bool] | None
    check_cancelled: Callable[[], None] | None = None
    reserve_calls: Callable[[int], bool] | None = None


@dataclass(frozen=True)
class ToolActivity:
    """将一次工具调用的结果或错误格式化成终端提示。"""

    name: str
    outcome: dict[str, str]
    warnings: tuple[str, ...] = ()

    def __str__(self) -> str:
        summary = terminal_text(self._summary())
        if self.warnings:
            return f"外部内容含可疑指令（{'、'.join(self.warnings)}）。\n{summary}"
        return summary

    def _summary(self) -> str:
        if "error" in self.outcome:
            return f"工具 {self.name} 执行失败：{self.outcome['error']}"
        if self.name in (READ_TEXT.name, READ_DOCS.name):
            return f"工具 {self.name} 已读取文本（{len(self.outcome['result'])} 字符）"
        if self.name in (LIST_FILES.name, SEARCH_TEXT.name, SEARCH_DOCS.name):
            return f"工具 {self.name} 已完成，返回 {len(json.loads(self.outcome['result'])['matches'])} 条结果"
        return f"工具 {self.name} 已执行，结果：{self.outcome['result']}"


def _decimal(value: object) -> Decimal:
    """只接受有限长度的十进制数字字符串。"""
    if (
        not isinstance(value, str)
        or len(value) > 64
        or re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", value) is None
    ):
        raise ToolError("操作数必须是最多 64 个字符的十进制数字字符串。")
    return Decimal(value)


def _calculate(arguments: dict[str, object], _context: ToolContext) -> str:
    """执行两个数的加、减、乘或除。"""
    if arguments.keys() != {"operation", "left", "right"}:
        raise ToolError("请提供 operation、left 和 right 三个参数。")
    operation = arguments["operation"]
    if not isinstance(operation, str) or operation not in OPERATIONS:
        raise ToolError("operation 必须是 add、subtract、multiply 或 divide。")
    left = _decimal(arguments["left"])
    right = _decimal(arguments["right"])
    if operation == "divide" and right == 0:
        raise ToolError("除数不能为零。")
    with localcontext() as context:
        context.prec = 128
        result = format(OPERATIONS[operation](left, right), "f")
    return result.rstrip("0").rstrip(".") if "." in result else result


def _current_datetime(arguments: dict[str, object], _context: ToolContext) -> str:
    """读取运行机器的当前日期时间和时区偏移。"""
    if arguments:
        raise ToolError("日期时间工具不接受参数。")
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _wait_seconds(
    arguments: dict[str, object], context: ToolContext, *, maximum: int
) -> str:
    """检查等待秒数，合法时调用本轮提供的等待函数。"""
    seconds = arguments.get("seconds")
    if arguments.keys() != {"seconds"} or type(seconds) is not int or not 1 <= seconds <= maximum:
        raise ToolError(f"等待时长必须是 1 到 {maximum} 之间的整数秒。")
    context.wait(seconds)
    return f"已等待 {seconds} 秒。"


def _is_private_path(path: Path) -> bool:
    """识别项目凭据目录、.env 和配置向导写入的临时文件。"""
    for part in path.parts:
        name = part.casefold()
        if name in (".env", VAULT_DIR.name.casefold()) or name.startswith(".env.stepbot-"):
            return True
    return False


def _workspace_path(path: object) -> Path:
    """从 StepBot 启动目录解析实际路径，越出该目录时报告错误。"""
    if not isinstance(path, str) or not path.strip() or ":" in path or "\x00" in path:
        raise ToolError("请提供相对于 StepBot 启动目录的文件路径，例如 stepbot/chat.py。")
    relative = Path(path.replace("\\", "/"))
    if relative.anchor or ".." in relative.parts or any(Path(part).is_reserved() for part in relative.parts):
        raise ToolError("只允许读取 StepBot 启动目录及其子目录中的文件。")
    try:
        target = (WORKSPACE_ROOT / relative).resolve()
    except (OSError, RuntimeError):
        raise ToolError("无法解析工作区路径。") from None
    # 检查解析后的实际位置，防止通过符号链接访问工作目录外的文件。
    if not target.is_relative_to(WORKSPACE_ROOT):
        raise ToolError("只允许读取 StepBot 启动目录及其子目录中的文件。")
    if _is_private_path(relative) or _is_private_path(target):
        raise ToolError("文件工具无法访问项目配置或凭据库。")
    return target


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
            relative = target.relative_to(WORKSPACE_ROOT).as_posix()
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


def _is_direct_path(path: Path) -> bool:
    """遍历时跳过符号链接、目录联接及无法解析的路径。"""
    try:
        return path.resolve() == path
    except (OSError, RuntimeError):
        return False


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
    return f"已写入 {target.relative_to(WORKSPACE_ROOT).as_posix()}（{len(data)} 字节）。"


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
    relative = target.relative_to(WORKSPACE_ROOT).as_posix()
    _confirm_tool(context, ToolProposal("应用补丁", f"目标：{target}\n{_patch_preview(text, updated, relative)}"))
    _replace_text_file(path, target, data, version)
    return f"已应用补丁：{relative}。"


def _confirm_tool(context: ToolContext, proposal: ToolProposal) -> None:
    """把操作预览交给终端审批，无法确认或用户拒绝时报告工具错误。"""
    if context.approve_tool is None:
        raise ToolError(APPROVAL_REQUIRED)
    if not context.approve_tool(proposal):
        raise ToolError("用户已拒绝此操作。")


def _run_shell(arguments: dict[str, object], context: ToolContext) -> str:
    """先预览并确认，再通过执行器运行选定的项目测试命令。"""
    if arguments.keys() - {"command", "directory"}:
        raise ToolError("只支持 command 和 directory 参数。")
    command = arguments.get("command")
    if not isinstance(command, str) or command not in TEST_COMMANDS:
        raise ToolError("请选择支持的测试命令：" + " 或 ".join(TEST_COMMANDS) + "。")

    requested_directory = arguments.get("directory", ".")
    directory = _workspace_path(requested_directory)
    if not directory.is_dir():
        raise ToolError("测试命令的工作目录不存在。")
    _confirm_tool(context, ToolProposal(
        "运行测试命令",
        f"工作目录：{str(directory)!r}\n命令：{command}\nPython：{sys.executable!r}\n"
        f"最多运行 {DEFAULT_TIMEOUT_SECONDS:g} 秒，保留 {DEFAULT_OUTPUT_BYTES // 1024} KiB 输出。"
        "\n执行结果会显示在终端并发给模型。",
    ))
    if _workspace_path(requested_directory) != directory:
        raise ToolError("工作目录在确认期间发生变化，请重新发起调用。")

    return _execute_python(["-m", *TEST_COMMANDS[command]], directory, context)


def _execute_python(arguments: list[str], directory: Path, context: ToolContext) -> str:
    """用统一的限制执行 Python，并整理退出码和可显示的输出。"""
    try:
        result = run_process(
            [sys.executable, "-B", "-X", "utf8", *arguments], workspace=WORKSPACE_ROOT,
            cwd=directory.relative_to(WORKSPACE_ROOT), check_cancelled=context.check_cancelled,
        )
    except ExecutionError as error:
        raise ToolError(str(error)) from None

    lines = [f"退出码：{result.returncode}"]
    if result.timed_out:
        lines.append(f"运行超过 {DEFAULT_TIMEOUT_SECONDS:g} 秒，进程已终止。")
    if result.output_truncated:
        lines.append(f"输出超过 {DEFAULT_OUTPUT_BYTES // 1024} KiB，保留前 {DEFAULT_OUTPUT_BYTES // 1024} KiB。")
    display = terminal_text(result.output.decode("utf-8", errors="replace"))
    lines.extend(("命令输出：", display or "（无输出）"))
    return "\n".join(lines)


def _python_info(arguments: dict[str, object], _context: ToolContext) -> str:
    """报告 Python 版本和执行限制。"""
    if arguments:
        raise ToolError("Python 运行环境查询不接受参数。")
    return json.dumps({
        "python_version": sys.version.split()[0],
        "platform": sys.platform,
        "timeout_seconds": DEFAULT_TIMEOUT_SECONDS,
        "max_output_bytes": DEFAULT_OUTPUT_BYTES,
        "max_code_bytes": MAX_PYTHON_CODE_BYTES,
        "output_root": PYTHON_RUNS_DIR,
    }, ensure_ascii=False)


def _python_output_entries(directory: Path) -> str:
    """预览输出目录下的文件和子目录，限制扫描数量。"""
    names = []
    try:
        if not _is_direct_path(directory):
            raise OSError
        with os.scandir(directory) as entries:
            for index, entry in enumerate(entries):
                if index == MAX_PYTHON_OUTPUT_ENTRIES:
                    names.append("（仅查看前 20 个目录条目）")
                    break
                target = Path(entry.path)
                if not _is_direct_path(target):
                    continue
                if entry.is_dir(follow_symlinks=False):
                    names.append(f"{entry.name!r}（目录）")
                elif entry.is_file(follow_symlinks=False):
                    names.append(repr(entry.name))
    except OSError:
        return "无法查看输出目录。"
    return "\n".join(names) or "（无生成文件）"


def _run_python(arguments: dict[str, object], context: ToolContext) -> str:
    """确认完整代码后，以单独的工作目录运行并报告生成的文件。"""
    code = arguments.get("code")
    if arguments.keys() != {"code"} or not isinstance(code, str) or not code.strip():
        raise ToolError("请提供非空的 Python 代码 code。")
    code = code.replace("\r\n", "\n")
    if any(ch not in "\n\t" and not ch.isprintable() for ch in code):
        raise ToolError("代码包含无法在确认预览中显示的字符。")
    if len(code.encode("utf-8")) > MAX_PYTHON_CODE_BYTES:
        raise ToolError(f"Python 代码最多支持 {MAX_PYTHON_CODE_BYTES // 1024} KiB。")

    relative = (Path(PYTHON_RUNS_DIR) / f"python-{uuid4().hex}").as_posix()
    directory = WORKSPACE_ROOT / relative
    if _workspace_path(relative) != directory:
        raise ToolError("Python 输出目录存在路径重定向。")
    _confirm_tool(context, ToolProposal(
        "执行 Python 代码",
        f"输出目录：{directory.as_posix()}\n"
        f"最多运行 {DEFAULT_TIMEOUT_SECONDS:g} 秒，保留 {DEFAULT_OUTPUT_BYTES // 1024} KiB 输出。\n"
        "代码以当前用户权限运行，执行结果会发给模型。\n\n"
        f"代码：\n{code}",
    ))
    if _workspace_path(relative) != directory:
        raise ToolError("Python 输出目录在确认期间发生变化，请重新发起调用。")
    if context.check_cancelled is not None:
        context.check_cancelled()
    try:
        directory.parent.mkdir(exist_ok=True)
        directory.mkdir()
    except OSError:
        raise ToolError("无法创建 Python 输出目录。") from None

    # 相对路径生成的文件保存在预览目录，-I 让 Python 忽略外部 Python 配置。
    result = _execute_python(["-I", "-u", "-c", code], directory, context)
    return f"{result}\n输出目录：{directory.as_posix()}\n目录内容：\n{_python_output_entries(directory)}"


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
        "path": target.relative_to(WORKSPACE_ROOT).as_posix(),
        "size_bytes": version[2],
        "modified_at": datetime.fromtimestamp(version[3] / 1_000_000_000).astimezone().isoformat(),
    }, ensure_ascii=False)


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


@dataclass(frozen=True)
class Tool:
    """保存模型能看到的名称和参数说明，以及实际执行操作的 Python 函数。"""

    name: str
    description: str
    properties: dict[str, object]
    handler: Callable[[dict[str, object], ToolContext], str]
    optional_parameters: tuple[str, ...] = ()
    max_argument_chars: int = 512
    previews_before_execution: bool = False
    external_output: bool = False

    def definition(self) -> dict[str, object]:
        """生成发给 Chat Completions 的工具定义。"""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": self.properties,
                    "required": [name for name in self.properties if name not in self.optional_parameters],
                    "additionalProperties": False,
                },
            },
        }


CALCULATOR = Tool(
    name="calculator",
    description="对两个十进制数执行一次加、减、乘或除。",
    properties={
        "operation": {"type": "string", "enum": list(OPERATIONS)},
        "left": {"type": "string", "description": "左操作数，使用十进制数字字符串。"},
        "right": {"type": "string", "description": "右操作数，使用十进制数字字符串。"},
    },
    handler=_calculate,
)
CURRENT_DATETIME = Tool(
    name="current_datetime",
    description="获取本机当前的日期、时间和时区偏移，不需要参数。",
    properties={},
    handler=_current_datetime,
)
WAIT_TOOL_NAME = "wait"
READ_TEXT = Tool(
    name="read_text_file",
    description=(
        "读取 StepBot 启动目录及其子目录中的 UTF-8 文本。path 使用相对于启动目录的路径，例如 stepbot/chat.py。"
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
FILE_INFO = Tool(
    name="file_info",
    description="查询启动目录内普通文件的路径、大小和修改时间。",
    properties={"path": {"type": "string"}},
    handler=_file_info,
    external_output=True,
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
RUN_SHELL = Tool(
    name="run_shell",
    description="经用户确认后运行当前 Python 环境中的 unittest 或 pytest，返回退出码和输出。",
    properties={
        "command": {"type": "string", "enum": list(TEST_COMMANDS)},
        "directory": {"type": "string", "description": "相对 StepBot 启动目录的工作目录，默认当前目录。"},
    },
    handler=_run_shell,
    optional_parameters=("directory",),
    previews_before_execution=True,
    external_output=True,
)
PYTHON_INFO = Tool(
    name="python_info",
    description="查询 Python 版本、平台、输出目录名称和运行限制。",
    properties={},
    handler=_python_info,
)
RUN_PYTHON = Tool(
    name="run_python",
    description="经用户确认后执行一段 Python 测试代码，返回退出码、输出和生成文件的目录。",
    properties={
        "code": {"type": "string", "description": "完整的 Python 代码。相对路径生成的文件留在输出目录。"},
    },
    handler=_run_python,
    max_argument_chars=6 * MAX_PYTHON_CODE_BYTES + 512,
    previews_before_execution=True,
    external_output=True,
)
RUN_SCRIPT_NAME = "run_tool_script"
SCRIPTABLE_TOOLS = frozenset({
    CALCULATOR.name, CURRENT_DATETIME.name, FILE_INFO.name, READ_TEXT.name, PYTHON_INFO.name,
})


class ToolRegistry:
    """注册已启用的工具，并在执行前落实工具权限。"""

    def __init__(
        self, *tools: Tool, ask_tools: frozenset[str] = frozenset(), script_permission: str = "deny"
    ) -> None:
        self._tools = {tool.name: tool for tool in tools}
        self._ask_tools = set(ask_tools)
        if script_permission != "deny":
            self._tools[RUN_SCRIPT_NAME] = self._script_tool()
            if script_permission == "ask":
                self._ask_tools.add(RUN_SCRIPT_NAME)

    def _script_tool(self) -> Tool:
        """用本次启动已启用的工具生成脚本参数说明。"""
        available = sorted(self._tools.keys() & SCRIPTABLE_TOOLS)
        tool_schema = {"type": "string", "enum": available} if available else {"type": "string"}
        return Tool(
            name=RUN_SCRIPT_NAME,
            description=(
                "按顺序组合已启用的计算或只读工具。"
                f"当前可用工具：{'、'.join(available) or '无'}。"
                "用对象 {\"from\": \"步骤 ID\"} 引用此前步骤的文本结果。"
            ),
            properties={
                "steps": {
                    "type": "array", "minItems": 1, "maxItems": MAX_SCRIPT_STEPS,
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "tool": tool_schema,
                            "arguments": {"type": "object"},
                        },
                        "required": ["id", "tool", "arguments"],
                        "additionalProperties": False,
                    },
                },
                "outputs": {
                    "type": "array", "items": {"type": "string"},
                    "description": "要返回给用户和模型的步骤 ID。",
                },
            },
            handler=self._run_script,
            max_argument_chars=MAX_SCRIPT_ARGUMENT_CHARS,
            external_output=True,
        )

    def _run_script(self, arguments: dict[str, object], context: ToolContext) -> str:
        """脚本只负责组合参数，子调用经过工具注册表的权限检查。"""
        def run_step(name: str, parameters: dict[str, object]) -> dict[str, str]:
            if context.check_cancelled is not None:
                context.check_cancelled()
            call: ToolCall = {
                "id": "script-step", "type": "function",
                "function": {"name": name, "arguments": json.dumps(parameters)},
            }
            return self.run(
                call, wait=context.wait, approve_tool=context.approve_tool,
                check_cancelled=context.check_cancelled,
            )

        try:
            return run_tool_script(
                arguments, available_tools=self._tools.keys() & SCRIPTABLE_TOOLS,
                run_step=run_step, reserve_calls=context.reserve_calls,
            )
        except ToolScriptError as error:
            raise ToolError(str(error)) from None

    @classmethod
    def from_env(cls, profile: str = DEFAULT_PROFILE) -> "ToolRegistry":
        """按每组工具的配置决定是否注册，以及调用前是否需要确认。"""
        settings = read_settings(TOOL_DEFAULTS)
        maximum = parse_wait_limit(settings[WAIT_MAX_SETTING])
        wait_tool = Tool(
            name=WAIT_TOOL_NAME,
            description=f"等待指定的整数秒数，单次最多 {maximum} 秒。等待完成后返回。",
            properties={"seconds": {"type": "integer", "minimum": 1, "maximum": maximum}},
            handler=partial(_wait_seconds, maximum=maximum),
        )
        public_settings: dict[str, object] = {}
        settings_tool = Tool(
            name=GET_SETTINGS_NAME,
            description="查询当前模型配置名称、模型 ID、已启用工具及公开的运行设置。",
            properties={},
            handler=partial(_get_settings, settings=public_settings),
        )
        groups = (
            (CALCULATOR_SETTING, (CALCULATOR,)),
            (DATETIME_SETTING, (CURRENT_DATETIME,)),
            (READ_FILE_SETTING, (READ_TEXT,)),
            (WRITE_FILE_SETTING, (WRITE_TEXT,)),
            (PATCH_FILE_SETTING, (PATCH_TEXT,)),
            (SEARCH_FILES_SETTING, (LIST_FILES, SEARCH_TEXT)),
            (MANAGE_FILES_SETTING, (FILE_INFO, MOVE_FILE, DELETE_FILE)),
            (WAIT_SETTING, (wait_tool,)),
            (HELP_TOOLS_SETTING, (READ_DOCS, SEARCH_DOCS, settings_tool)),
            (SHELL_SETTING, (RUN_SHELL,)),
            (PYTHON_SETTING, (PYTHON_INFO, RUN_PYTHON)),
        )
        tools = []
        ask_tools = set()
        for setting_name, group in groups:
            permission = parse_tool_permission(setting_name, settings[setting_name])
            if permission == "deny":
                continue
            tools.extend(group)
            if permission == "ask":
                ask_tools.update(tool.name for tool in group)

        script_permission = parse_tool_permission(TOOL_SCRIPT_SETTING, settings[TOOL_SCRIPT_SETTING])
        registry = cls(*tools, ask_tools=frozenset(ask_tools), script_permission=script_permission)
        if settings_tool in tools:
            _, model_setting, _ = model_config_names(profile)
            public_settings.update({
                "profile": profile,
                "model": read_settings({model_setting: ""})[model_setting].strip(),
                "enabled_tools": sorted(registry._tools),
                "tools_requiring_approval": sorted(
                    tool.name for tool in registry._tools.values()
                    if tool.name in registry._ask_tools or tool.previews_before_execution
                ),
                "model_request_timeout_seconds": REQUEST_TIMEOUT,
            })
            if wait_tool in tools:
                public_settings["wait_max_seconds"] = maximum
        return registry

    def definitions(self) -> list[dict[str, object]]:
        """返回当前已启用的工具定义。"""
        return [tool.definition() for tool in self._tools.values()]

    def has_external_output(self, name: str) -> bool:
        """判断工具结果是否可能包含来自文件、命令等外部来源的数据。"""
        tool = self._tools.get(name)
        return tool is not None and tool.external_output

    @property
    def enabled(self) -> bool:
        """返回本次启动是否注册了内置工具。"""
        return bool(self._tools)

    def status(self) -> str:
        """返回内置工具的启用状态。"""
        labels = (
            (CALCULATOR.name, "计算器"),
            (CURRENT_DATETIME.name, "日期时间"),
            (WAIT_TOOL_NAME, "等待"),
            (READ_TEXT.name, "文本读取"),
            (LIST_FILES.name, "文件搜索"),
            (WRITE_TEXT.name, "文本写入"),
            (FILE_INFO.name, "文件管理"),
            (PATCH_TEXT.name, "补丁编辑"),
            (GET_SETTINGS_NAME, "设置与帮助"),
            (RUN_SHELL.name, "Shell 测试"),
            (RUN_PYTHON.name, "Python 执行"),
            (RUN_SCRIPT_NAME, "组合工具脚本"),
        )
        states = []
        for name, label in labels:
            tool = self._tools.get(name)
            if tool is None:
                state = "已停用"
            elif name in self._ask_tools or tool.previews_before_execution:
                state = "执行前确认"
            else:
                state = "已启用"
            states.append(f"{label}：{state}")
        return " · ".join(states)

    def run(
        self, call: ToolCall, *, wait: Callable[[int], None] = sleep,
        approve_tool: Callable[[ToolProposal], bool] | None = None,
        check_cancelled: Callable[[], None] | None = None,
        reserve_calls: Callable[[int], bool] | None = None,
        external_warning: bool = False,
    ) -> dict[str, str]:
        """按名称找到已启用的工具，解析参数后返回结果或错误。"""
        function = call["function"]
        tool = self._tools.get(function["name"])
        if tool is None:
            return {"error": "该工具未注册或未启用。"}
        raw_arguments = function["arguments"]
        if len(raw_arguments) > tool.max_argument_chars:
            return {"error": f"工具参数必须是长度不超过 {tool.max_argument_chars} 字符的 JSON 对象。"}
        try:
            arguments = json.loads(raw_arguments)
        except (ValueError, RecursionError):
            return {"error": "工具参数不是有效的 JSON。"}
        if not isinstance(arguments, dict):
            return {"error": f"工具参数必须是长度不超过 {tool.max_argument_chars} 字符的 JSON 对象。"}
        approval = approve_tool
        if tool.previews_before_execution:
            if approve_tool is None:
                return {"error": APPROVAL_REQUIRED}
            if external_warning:
                def approve_with_notice(proposal: ToolProposal) -> bool:
                    return approve_tool(replace(
                        proposal, preview_text=f"{EXTERNAL_APPROVAL_NOTICE}\n{proposal.preview_text}"
                    ))
                approval = approve_with_notice
        try:
            context = ToolContext(wait, approval, check_cancelled, reserve_calls)
            # 提供专用预览的工具会自行请求确认，避免重复询问。
            if tool.name in self._ask_tools and not tool.previews_before_execution:
                _confirm_tool(context, ToolProposal(
                    f"调用工具 {tool.name}",
                    f"参数：{json.dumps(arguments, indent=2)}",
                ))
            return {"result": tool.handler(arguments, context)}
        except ToolError as error:
            return {"error": str(error)}
        except RecursionError:
            return {"error": "工具参数嵌套过深。"}
