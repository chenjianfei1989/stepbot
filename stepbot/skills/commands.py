"""处理列出和切换本地技能的终端命令。"""

from ..session import SessionError
from .local import LocalSkills


_USAGE = "用法：/skills list、/skills use 名称、/skills off"


def parse_skills_command(command: str) -> list[str] | None:
    """识别 /skills，返回命令名称后面的参数。"""
    words = command.split()
    if words and words[0] == "/skills":
        return words[1:]
    return None


def manage_skills(skills: LocalSkills, arguments: list[str]) -> str:
    """在本地执行技能命令，返回终端提示。"""
    if not arguments or arguments == ["list"]:
        active = skills.active.name if skills.active is not None else "无"
        available = "、".join(skills.names()) or "无"
        return f"本地技能：{available}\n当前技能：{active}\n{_USAGE}"
    if len(arguments) == 2 and arguments[0] == "use":
        skill = skills.activate(arguments[1])
        return f"已激活技能：{skill.name}。"
    if arguments == ["off"]:
        skills.clear()
        return "已停用当前技能。"
    raise SessionError(_USAGE)
