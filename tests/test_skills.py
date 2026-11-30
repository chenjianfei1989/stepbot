"""验证本地技能的命令、会话边界和模型上下文。"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from stepbot.conversation.chat import Conversation
from stepbot.session import SessionError
from stepbot.skills.local import MAX_SKILL_BYTES, LocalSkills
from stepbot.tools import ToolRegistry


class LocalSkillTests(unittest.TestCase):
    def setUp(self) -> None:
        """准备临时技能目录、模拟模型和测试会话。"""
        self.workspace = Path(self.enterContext(TemporaryDirectory()))
        directory = self.workspace / "skills" / "brief-summary"
        directory.mkdir(parents=True)
        self.skill_file = directory / "SKILL.md"
        self.skill_file.write_text("用【技能测试标记】开头，再给出一句摘要。", encoding="utf-8")
        self.skills = LocalSkills(self.workspace)
        self.model = Mock()
        self.requests = []

        def reply(messages, **kwargs):
            """记录发送给测试模型的消息，并返回预定的文字。"""
            self.requests.append(list(messages))
            yield "示例答复"

        self.model.stream_reply.side_effect = reply
        self.sessions = Mock()
        self.sessions.create.side_effect = ["first", "second"]
        self.memories = Mock()
        self.memories.recent_preferences.return_value = ["喜欢简洁回答"]
        self.conversation = Conversation(
            self.model, self.sessions, None, ToolRegistry(), memories=self.memories, skills=self.skills,
        )

    def command(self, command: str) -> str:
        """解析并执行技能命令，取得终端应显示的结果。"""
        local = self.conversation.local_data_command(command)
        assert local is not None
        return local()

    def test_list_activate_use_and_turn_off(self) -> None:
        """验证技能可以列出、激活、参与模型请求和停用。"""
        self.assertIn("本地技能：brief-summary", self.command("/skills list"))
        self.assertIn("当前技能：无", self.command("/skills"))
        self.assertIn("已激活技能", self.command("/skills use brief-summary"))
        self.assertFalse(self.requests)
        self.conversation.answer("总结内容")
        request = self.requests[-1]
        self.assertEqual(request[0]["role"], "system")
        self.assertIn("喜欢简洁回答", request[0]["content"])
        self.assertIn("【技能测试标记】", request[0]["content"])
        self.assertEqual(request[-1], {"role": "user", "content": "总结内容"})
        self.assertNotIn("【技能测试标记】", str(self.conversation.history))
        self.assertNotIn("【技能测试标记】", str(self.sessions.append_turn.call_args))

        self.command("/skills off")
        self.conversation.answer("继续")
        self.assertNotIn("【技能测试标记】", str(self.requests[-1]))
        self.command("/skills use brief-summary")
        self.conversation.start_new()
        self.assertIn("当前技能：无", self.command("/skills list"))

    def test_bad_files_and_names_leave_active_skill_in_place(self) -> None:
        """验证文件或技能名称无效时，原来的激活状态仍可用。"""
        self.command("/skills use brief-summary")
        previous = self.skills.active
        for name in ("../brief-summary", "unknown"):
            with self.subTest(name=name), self.assertRaises(SessionError):
                self.command(f"/skills use {name}")
        for content in (b" " * (MAX_SKILL_BYTES + 1), b"\xff", b""):
            with self.subTest(size=len(content)), self.assertRaises(SessionError):
                self.skill_file.write_bytes(content)
                self.command("/skills use brief-summary")
        self.assertIs(self.skills.active, previous)

    def test_install_uses_previewed_bytes_and_requires_explicit_activation(self) -> None:
        """验证安装保存的是预览过的内容，并且需要单独激活。"""
        url = "https://example.org/skills/SKILL.md"
        final_url = "https://example.org/releases/SKILL.md"
        data = "# 新技能\n请先写一个摘要。\n".encode()
        target = self.workspace / "skills" / "published" / "SKILL.md"
        response = final_url, "text/plain", None, data
        with patch("stepbot.skills.install.fetch_public_document", return_value=response) as fetch:
            preview = self.command(f"/skills install published {url}")
            self.assertIn(final_url, preview)
            self.assertIn("请先写一个摘要。", preview)
            self.assertFalse(target.parent.exists())
            self.assertNotIn("published", self.command("/skills list"))
            self.assertIn("已安装技能", self.command("/skills confirm"))
            fetch.assert_called_once()
        self.assertEqual(target.read_bytes(), data)
        self.assertIn("published", self.command("/skills list"))
        self.assertIsNone(self.skills.active)
        self.command("/skills use published")
        self.conversation.answer("总结")
        self.assertIn("请先写一个摘要。", self.requests[-1][0]["content"])

    def test_cancel_and_existing_destination_prevent_installation(self) -> None:
        """验证取消和同名目录冲突都能阻止安装。"""
        url = "https://example.org/SKILL.md"
        target = self.workspace / "skills" / "published" / "SKILL.md"
        response = url, "text/plain", None, b"# Demo"
        with patch("stepbot.skills.install.fetch_public_document", return_value=response):
            self.command(f"/skills install published {url}")
            self.command("/skills cancel")
            with self.assertRaises(SessionError):
                self.command("/skills confirm")
            self.assertFalse(target.parent.exists())
            self.command(f"/skills install published {url}")
            target.parent.mkdir()
            target.write_bytes(b"existing skill")
            with self.assertRaises(SessionError):
                self.command("/skills confirm")
        self.assertEqual(target.read_bytes(), b"existing skill")
