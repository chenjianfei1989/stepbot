"""在命令行查询结构化运行日志。"""

import json
import sys

from ..logs.runtime_log import read_events


def run_diagnostics(selector: str) -> int:
    """只读取运行日志，结果以 JSON Lines 输出。"""
    try:
        events = read_events(selector)
    except OSError:
        print("StepBot：无法读取运行日志。", file=sys.stderr)
        return 1
    if not events:
        print("StepBot：没有匹配的运行记录。", file=sys.stderr)
    for entry in events:
        print(json.dumps(entry, ensure_ascii=True))
    return 0
