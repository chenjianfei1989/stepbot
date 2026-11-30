"""读取工作区的 Markdown 技能并保存当前会话的激活状态。"""

import re
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile

from ..session import SessionError


MAX_SKILL_BYTES = 16 * 1024
_SKILL_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


@dataclass(frozen=True)
class Skill:
    """保存激活时读取的名称和技能正文。"""

    name: str
    instructions: str


@dataclass(frozen=True)
class SkillPreview:
    """保留已预览的技能、最终来源及原始文件。"""

    skill: Skill
    source: str
    data: bytes


def decode_skill(data: bytes) -> str:
    """校验本地或远程 Markdown 的长度、编码和正文。"""
    if len(data) > MAX_SKILL_BYTES:
        raise SessionError("SKILL.md 大小不能超过 16 KiB。")
    try:
        instructions = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise SessionError("SKILL.md 需要使用 UTF-8 编码。") from None
    if not instructions.strip():
        raise SessionError("SKILL.md 需要包含技能说明。")
    return instructions


class LocalSkills:
    """使用启动目录下的 skills/<名称>/SKILL.md，一次激活一个技能。"""

    def __init__(self, workspace: Path) -> None:
        """绑定技能根目录，并初始化当前激活技能与待确认安装。"""
        self._root = workspace.resolve() / "skills"
        self.active: Skill | None = None
        self.pending_install: SkillPreview | None = None

    def _skill_directory(self, name: str) -> Path:
        """校验技能名称，并定位工作区内对应的技能目录。"""
        if len(name) > 64 or not _SKILL_NAME.fullmatch(name):
            raise SessionError("技能名称应为最多 64 个小写字母、数字和连字符。")
        return self._root / name

    def _skill_file(self, name: str) -> Path:
        """定位技能正文，要求存在工作区内可读取的普通文件。"""
        path = self._skill_directory(name) / "SKILL.md"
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
            instructions = decode_skill(data).strip()
        except (OSError, RuntimeError):
            raise SessionError(f"无法读取本地技能：{name}。") from None
        self.active = Skill(name, instructions)
        return self.active

    def install_destination(self, name: str) -> Path:
        """确定新技能的文件位置，已有同名目录时停止。"""
        directory = self._skill_directory(name)
        try:
            if directory.resolve() != directory:
                raise SessionError("技能目录必须位于当前工作区的原始位置。")
            if directory.exists():
                raise SessionError(f"同名技能目录已存在：{name}。")
        except (OSError, RuntimeError):
            raise SessionError("无法检查技能安装目录。") from None
        return directory / "SKILL.md"

    def install(self, preview: SkillPreview) -> None:
        """把刚确认的正文保存到新目录，完整写入后再公开文件。"""
        target = self.install_destination(preview.skill.name)
        temporary: Path | None = None
        created_directory = False
        try:
            self._root.mkdir(exist_ok=True)
            target.parent.mkdir()
            created_directory = True
            with NamedTemporaryFile(dir=target.parent, delete=False) as output:
                temporary = Path(output.name)
                output.write(preview.data)
            # 确认后本地若已有同名文件，保留它。
            target.hardlink_to(temporary)
        except FileExistsError:
            raise SessionError(f"同名技能目录或文件已存在：{preview.skill.name}。") from None
        except OSError:
            raise SessionError(f"无法保存技能：{preview.skill.name}。") from None
        finally:
            try:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
                if created_directory and not target.exists():
                    target.parent.rmdir()
            except OSError:
                pass

    def clear(self) -> None:
        """清除当前激活的技能。"""
        self.active = None
