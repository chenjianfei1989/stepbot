"""读取工作区的 Markdown 技能并保存当前会话的激活状态。"""

import re
from dataclasses import dataclass
from pathlib import Path

from ..session import SessionError


MAX_SKILL_BYTES = 16 * 1024
_SKILL_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


@dataclass(frozen=True)
class Skill:
    """保存激活时读取的名称和技能正文。"""

    name: str
    instructions: str


class LocalSkills:
    """使用启动目录下的 skills/<名称>/SKILL.md，一次激活一个技能。"""

    def __init__(self, workspace: Path) -> None:
        self._root = workspace.resolve() / "skills"
        self.active: Skill | None = None

    def _skill_file(self, name: str) -> Path:
        if len(name) > 64 or not _SKILL_NAME.fullmatch(name):
            raise SessionError("技能名称应为最多 64 个小写字母、数字和连字符。")
        path = self._root / name / "SKILL.md"
        # 保持技能目录和文件在当前工作区的原始位置。
        if path.resolve() != path or not path.is_file():
            raise SessionError(f"找不到本地技能：{name}。")
        return path

    def names(self) -> list[str]:
        """列出工作区中能定位到 SKILL.md 的技能名称。"""
        try:
            if self._root.resolve() != self._root or not self._root.exists():
                return []
            names = []
            for directory in self._root.iterdir():
                try:
                    self._skill_file(directory.name)
                except SessionError:
                    continue
                names.append(directory.name)
            return sorted(names)
        except (OSError, RuntimeError):
            raise SessionError("无法列出工作区的本地技能。") from None

    def activate(self, name: str) -> Skill:
        """读取并校验技能，成功后替换当前激活的技能。"""
        try:
            with self._skill_file(name).open("rb") as source:
                data = source.read(MAX_SKILL_BYTES + 1)
            if len(data) > MAX_SKILL_BYTES:
                raise SessionError("SKILL.md 大小不能超过 16 KiB。")
            instructions = data.decode("utf-8-sig").strip()
        except UnicodeDecodeError:
            raise SessionError("SKILL.md 需要使用 UTF-8 编码。") from None
        except (OSError, RuntimeError):
            raise SessionError(f"无法读取本地技能：{name}。") from None
        if not instructions:
            raise SessionError("SKILL.md 需要包含技能说明。")
        self.active = Skill(name, instructions)
        return self.active

    def clear(self) -> None:
        """清除当前激活的技能。"""
        self.active = None
