"""把发往模型的 JSON 请求体追加到本地日志。"""

import json
from datetime import datetime, timezone
from pathlib import Path


MODEL_REQUEST_LOG = Path(__file__).resolve().parents[1] / ".stepbot-logs" / "model-requests.jsonl"


def log_model_request(body: dict[str, object]) -> None:
    """记录请求时间和正文，文件写入失败时让对话继续。"""
    entry = {"timestamp": datetime.now(timezone.utc).isoformat(), "body": body}
    try:
        MODEL_REQUEST_LOG.parent.mkdir(parents=True, exist_ok=True)
        with MODEL_REQUEST_LOG.open("a", encoding="utf-8", errors="backslashreplace") as log:
            log.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        # 调试日志写不进去时，仍然照常发送模型请求。
        pass
