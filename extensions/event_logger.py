"""把问答和工具事件写入工作区的独立 JSONL 日志。"""

import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from stepbot.extensions.events import EventCallback, EventName, ExtensionEvent


_LOG_FILE = Path(__file__).resolve().parents[1] / ".stepbot-logs" / "extension-events.jsonl"


def _record(event: ExtensionEvent) -> None:
    """记录事件时间和元数据，方便按会话核对执行顺序。"""
    entry = {"timestamp": datetime.now(timezone.utc).isoformat(), **asdict(event)}
    _LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with _LOG_FILE.open("a", encoding="utf-8") as log:
        log.write(json.dumps(entry, ensure_ascii=False) + "\n")


def register_events() -> dict[EventName, EventCallback]:
    """声明要记录的问答和工具事件。"""
    return {"turn_started": _record, "tool_finished": _record, "turn_saved": _record}
