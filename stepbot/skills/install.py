"""获取待安装的公开 Markdown，并生成供用户核对的预览。"""

from urllib.parse import urlsplit

from ..session import SessionError
from ..tool_safety import terminal_text
from ..tools.types import ToolError
from ..tools.web_reader import fetch_public_document
from .local import MAX_SKILL_BYTES, LocalSkills, Skill, SkillPreview, decode_skill


def preview_install(skills: LocalSkills, name: str, url: str) -> str:
    """下载后展示最终来源和正文，等待单独的终端确认。"""
    skills.pending_install = None
    destination = skills.install_destination(name)
    try:
        source, _, _, data = fetch_public_document(
            url, None, media_types=("text/plain", "text/markdown"), max_bytes=MAX_SKILL_BYTES, https_only=True,
        )
    except ToolError as error:
        raise SessionError(f"无法下载技能：{error}") from None
    if not urlsplit(source).path.lower().endswith(".md"):
        raise SessionError("请提供指向 Markdown 文件的公开 HTTPS 原文链接。")
    instructions = decode_skill(data)
    skills.pending_install = SkillPreview(Skill(name, instructions), source, data)
    return terminal_text(
        f"技能：{name}\n来源：{source}\n保存到：{destination}\n\n"
        f"技能正文\n-----\n{instructions}\n-----\n"
        "输入 /skills confirm 安装，或 /skills cancel 放弃。"
    )
