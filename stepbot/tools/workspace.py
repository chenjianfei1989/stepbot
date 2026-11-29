"""定义工具的工作区，并集中校验文件路径。"""

from pathlib import Path

from ..credentials import VAULT_DIR
from ..logs.model_request_log import MODEL_REQUEST_LOG
from .types import ToolError

# 工具使用 StepBot 启动时的工作目录。
WORKSPACE_ROOT = Path.cwd().resolve()
_PRIVATE_NAMES = {".env", VAULT_DIR.name.casefold(), MODEL_REQUEST_LOG.parent.name.casefold()}


def _is_private_path(path: Path) -> bool:
    """识别凭据、本地配置和模型请求日志。"""
    for part in path.parts:
        name = part.casefold()
        if name in _PRIVATE_NAMES or name.startswith(".env.stepbot-"):
            return True
    return False


def _workspace_path(path: object) -> Path:
    """从 StepBot 启动目录解析实际路径，越出该目录时报告错误。"""
    if not isinstance(path, str) or not path.strip() or ":" in path or "\x00" in path:
        raise ToolError("请提供相对于 StepBot 启动目录的文件路径，例如 stepbot/conversation/chat.py。")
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
        raise ToolError("文件工具无法访问项目配置、凭据库或模型请求日志。")
    return target


def _is_direct_path(path: Path) -> bool:
    """遍历时跳过符号链接、目录联接及无法解析的路径。"""
    try:
        return path.resolve() == path
    except (OSError, RuntimeError):
        return False
