"""在约定的工作目录和资源限制下运行本地进程。"""

import math
import os
import signal
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from threading import Event, Thread
from time import monotonic
from typing import BinaryIO

from ._windows_job import WindowsJob

DEFAULT_TIMEOUT_SECONDS = 30.0
DEFAULT_OUTPUT_BYTES = 64 * 1024

# Windows 上先启动这段固定代码，父进程加入 Job 后才允许它启动目标程序。
_WINDOWS_LAUNCHER = r"""
import subprocess
import sys

if sys.stdin.buffer.read(1) != b"1":
    raise SystemExit(125)
try:
    raise SystemExit(subprocess.call(sys.argv[1:], stdin=subprocess.DEVNULL))
except OSError:
    sys.stderr.buffer.write("StepBot：无法启动指定的程序。\n".encode("utf-8"))
    raise SystemExit(125)
"""


class ExecutionError(Exception):
    """可在终端显示的执行配置或进程错误。"""


@dataclass(frozen=True)
class ExecutionResult:
    """记录退出码、合并后的输出和触发的限制。"""

    returncode: int
    output: bytes
    timed_out: bool
    output_truncated: bool


def _working_directory(workspace: Path, cwd: Path) -> Path:
    """将相对路径解析为工作区里的实际目录。"""
    if cwd.anchor:
        raise ExecutionError("工作目录须使用相对于工作区的路径。")
    try:
        root = workspace.resolve(strict=True)
        directory = (root / cwd).resolve(strict=True)
        if directory.is_relative_to(root) and directory.is_dir():
            return directory
    except (OSError, RuntimeError):
        pass
    raise ExecutionError("工作目录须是工作区内已存在的目录。")


def _read_output(
    pipe: BinaryIO,
    limit: int,
    output: bytearray,
    overflow: Event,
    stopped: Event,
    errors: list[OSError],
) -> None:
    """分块读取合并输出，超限后通知调用方终止进程。"""
    try:
        with pipe:
            if os.name != "nt":
                os.set_blocking(pipe.fileno(), False)
            while True:
                chunk = pipe.read(8192)
                if chunk is None:
                    if stopped.wait(0.01):
                        return
                    continue
                if not chunk:
                    return
                remaining = limit - len(output)
                output.extend(chunk[:remaining])
                if len(chunk) > remaining:
                    overflow.set()
                    # 保持读端打开，等执行线程终止进程后再关闭。
                    stopped.wait()
                    return
    except OSError as error:
        errors.append(error)
        overflow.set()


def _has_exited(process: subprocess.Popen[bytes], windows: bool) -> bool:
    """检查进程是否已退出，并在支持 waitid 的平台保留退出进程的 PID。"""
    if windows or not hasattr(os, "waitid"):
        return process.poll() is not None
    # 暂时保留退出进程的 PID，回收进程组后再调用 wait()。
    return os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None


def _stop_process(process: subprocess.Popen[bytes], job: WindowsJob | None, in_job: bool) -> None:
    """回收同一次执行启动的进程，等待直接启动的进程退出。"""
    if job is not None:
        job.close()
        # 加入作业失败时，启动进程仍在等待许可，需要单独停止。
        if not in_job and process.poll() is None:
            process.kill()
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait()


def run_process(
    argv: Sequence[str],
    *,
    workspace: Path,
    cwd: Path = Path("."),
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    max_output_bytes: int = DEFAULT_OUTPUT_BYTES,
    check_cancelled: Callable[[], None] | None = None,
) -> ExecutionResult:
    """以已知的程序路径启动本地进程，并限制继承的环境、时间和输出。"""
    if isinstance(argv, (str, bytes)) or not argv or any(
        not isinstance(part, str) or "\x00" in part for part in argv
    ):
        raise ExecutionError("请逐项提供可执行程序路径和参数。")
    if type(timeout_seconds) not in (float, int) or not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
        raise ExecutionError("执行超时须是大于零的有限秒数。")
    if type(max_output_bytes) is not int or max_output_bytes <= 0:
        raise ExecutionError("输出上限须是大于零的整数字节数。")

    executable = Path(argv[0])
    windows = os.name == "nt"
    if not executable.is_absolute() or not executable.is_file() or (
        windows and executable.suffix.lower() != ".exe"
    ):
        raise ExecutionError("请指定已存在的可执行程序的绝对路径。Windows 仅接受 .exe。")
    directory = _working_directory(workspace, cwd)

    # 显式构造子进程的环境，凭据、PATH 和 Python 配置都不会自动传入。
    environment = {}
    command = list(argv)
    if windows:
        system_root = os.environ.get("SystemRoot")
        if not system_root:
            raise ExecutionError("缺少 Windows 的 SystemRoot 环境变量。")
        environment["SystemRoot"] = system_root
        bootstrap = str(Path(sys.base_prefix) / "python.exe")
        command = [bootstrap, "-I", "-S", "-c", _WINDOWS_LAUNCHER, *command]

    output = bytearray()
    overflow = Event()
    stopped = Event()
    read_errors: list[OSError] = []
    timed_out = False
    deadline = monotonic() + timeout_seconds
    process = None
    job = None
    in_job = False
    reader = None
    try:
        try:
            if check_cancelled is not None:
                check_cancelled()
            job = WindowsJob() if windows else None
            process = subprocess.Popen(
                command, cwd=directory, env=environment,
                stdin=subprocess.PIPE if windows else subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0,
                start_new_session=not windows,
                creationflags=subprocess.CREATE_NO_WINDOW if windows else 0,
            )
            pipe = process.stdout
            assert pipe is not None
            reader = Thread(
                target=_read_output, args=(pipe, max_output_bytes, output, overflow, stopped, read_errors)
            )
            if job is not None:
                assert process.stdin is not None
                with process.stdin as gate:
                    job.add(process.pid)
                    in_job = True
                    gate.write(b"1")
            reader.start()
            while not _has_exited(process, windows) and not overflow.is_set():
                if check_cancelled is not None:
                    check_cancelled()
                remaining = deadline - monotonic()
                if remaining <= 0:
                    timed_out = True
                    break
                overflow.wait(min(remaining, 0.02))
        finally:
            try:
                if process is not None:
                    _stop_process(process, job, in_job)
                elif job is not None:
                    job.close()
            finally:
                stopped.set()
                if reader is not None and reader.ident is not None:
                    reader.join()
                elif process is not None and process.stdout is not None:
                    process.stdout.close()
                if process is not None and process.stdin is not None:
                    process.stdin.close()
    except OSError:
        raise ExecutionError("无法启动或回收本地进程，请检查程序路径和系统权限。") from None

    if read_errors:
        raise ExecutionError("无法读取本地进程输出。")
    assert process.returncode is not None
    return ExecutionResult(process.returncode, bytes(output), timed_out, overflow.is_set())
