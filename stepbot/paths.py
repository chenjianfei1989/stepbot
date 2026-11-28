"""集中定义配置与运行日志的存放位置。"""

import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
_configured = os.environ.get("STEPBOT_DATA_DIR", "").strip()
DATA_DIR = Path(_configured).expanduser().resolve() if _configured else PROJECT_ROOT
LOG_DIR = DATA_DIR / ".stepbot-logs"
