"""记录固定字段的运行日志，并关联同一次问答中的各项操作。"""

import json
import re
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from threading import Lock
from time import monotonic
from uuid import uuid4

from ..paths import LOG_DIR


RUNTIME_LOG = LOG_DIR / "runtime.jsonl"
DIAGNOSTIC_ID = re.compile(r"(?:[a-f0-9]{32}|T[1-9][0-9]{0,19})")
_TOOL_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")
_WRITE_LOCK = Lock()


@dataclass(frozen=True)
class _Trace:
    id: str
    session_id: str | None = None
    task_id: int | None = None
    parent_id: str | None = None


_TRACE: ContextVar[_Trace | None] = ContextVar("runtime_trace", default=None)


@contextmanager
def trace_run(*, session_id: str | None = None, task_id: int | None = None) -> Iterator[None]:
    """为当前问答或任务执行创建一个追踪 ID。"""
    safe_session = session_id if isinstance(session_id, str) and re.fullmatch(r"[a-f0-9]{32}", session_id) else None
    token = _TRACE.set(_Trace(uuid4().hex, safe_session, task_id))
    try:
        yield
    finally:
        _TRACE.reset(token)


@dataclass
class Operation:
    status: str = "completed"


@contextmanager
def log_operation(event: str, *, tool_name: str | None = None) -> Iterator[Operation]:
    """记录耗时与状态，子操作可通过 parent_id 回溯调用来源。"""
    trace = _TRACE.get() or _Trace(uuid4().hex)
    identifier = uuid4().hex
    token = _TRACE.set(replace(trace, parent_id=identifier))
    start = monotonic()
    operation = Operation()
    try:
        yield operation
    except (GeneratorExit, KeyboardInterrupt):
        operation.status = "interrupted"
        raise
    except Exception as error:
        operation.status = "interrupted" if type(error).__name__ in {"TurnCancelled", "_TaskSuperseded"} else "failed"
        raise
    finally:
        _TRACE.reset(token)
        fields: dict[str, str | int] = {
            "event": event, "status": operation.status, "id": identifier,
            "trace_id": trace.id, "duration_ms": round((monotonic() - start) * 1000),
        }
        if trace.parent_id is not None:
            fields["parent_id"] = trace.parent_id
        if trace.session_id is not None:
            fields["session_id"] = trace.session_id
        if trace.task_id is not None:
            fields["task_id"] = f"T{trace.task_id}"
        if tool_name is not None:
            fields["tool"] = tool_name if _TOOL_NAME.fullmatch(tool_name) else "unknown"
        _write(fields)


def log_task_change(event: str, task_id: int) -> None:
    """只记录任务编号与操作名称，任务正文留在数据库。"""
    identifier = uuid4().hex
    _write({"event": event, "status": "completed", "task_id": f"T{task_id}", "id": identifier, "trace_id": identifier})


def _write(fields: dict[str, str | int]) -> None:
    """给结构化事件附上 UTC 时间，并以单行 JSON 追加到日志。"""
    entry = {"timestamp": datetime.now(timezone.utc).isoformat(), **fields}
    data = (json.dumps(entry, ensure_ascii=True) + "\n").encode("utf-8")
    try:
        with _WRITE_LOCK:
            RUNTIME_LOG.parent.mkdir(parents=True, exist_ok=True)
            # 每条记录一次追加。即使有多个进程，单条日志也无需分块写入。
            with RUNTIME_LOG.open("ab", buffering=0) as stream:
                stream.write(data)
    except OSError:
        # 日志不可写时保留原有问答与任务行为。
        pass


def read_events(selector: str) -> list[dict[str, object]]:
    """按执行、会话或任务 ID 查找最近 30 条记录，跳过不完整的行。"""
    events: deque[dict[str, object]] = deque(maxlen=30)
    try:
        stream = RUNTIME_LOG.open("rb")
    except FileNotFoundError:
        return []
    with stream:
        for line in stream:
            try:
                entry = json.loads(line)
            except (ValueError, UnicodeError, RecursionError):
                continue
            if not isinstance(entry, dict):
                continue
            if selector == "recent" or any(entry.get(key) == selector for key in ("id", "trace_id", "session_id", "task_id")):
                events.append(entry)
    return list(events)
