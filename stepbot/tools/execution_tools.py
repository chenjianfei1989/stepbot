"""通过终端审批运行项目测试或 Python 代码。"""

import json
import os
import sys
from pathlib import Path
from uuid import uuid4

from ..processes.execution import DEFAULT_OUTPUT_BYTES, DEFAULT_TIMEOUT_SECONDS, ExecutionError, run_process
from ..tool_safety import terminal_text
from . import workspace
from .types import Tool, ToolContext, ToolError, ToolProposal, _confirm_tool
from .workspace import _is_direct_path, _workspace_path


PYTHON_RUNS_DIR = ".stepbot-runs"
MAX_PYTHON_CODE_BYTES = 8 * 1024
MAX_PYTHON_OUTPUT_ENTRIES = 20
TEST_COMMANDS = {
    "python -m unittest discover -s tests": ("unittest", "discover", "-s", "tests"),
    "python -m pytest": ("pytest",),
}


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
            [sys.executable, "-B", "-X", "utf8", *arguments], workspace=workspace.WORKSPACE_ROOT,
            cwd=directory.relative_to(workspace.WORKSPACE_ROOT), check_cancelled=context.check_cancelled,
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
    directory = workspace.WORKSPACE_ROOT / relative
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
