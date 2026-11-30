"""验证提示词包加载，以及提示词在实际模型请求里的组织顺序。"""

import io
import json
import unittest
from http.client import HTTPMessage
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from stepbot.conversation.chat import Conversation
from stepbot.config import ConfigError
from stepbot.knowledge.retrieval.text import Chunk, Match
from stepbot.model import ModelClient
from stepbot.conversation.prompts import MAX_PROMPT_BYTES, PROMPT_PACK_SETTING, load_prompt_pack
from stepbot.skills.local import LocalSkills, Skill
from stepbot.tool_safety import EXTERNAL_CONTENT_GUIDANCE
from stepbot.tools import ToolRegistry


class PromptPackTests(unittest.TestCase):
    def setUp(self) -> None:
        """创建临时的提示词包目录和测试文件。"""
        self.workspace = Path(self.enterContext(TemporaryDirectory()))
        self.pack = self.workspace / "prompts" / "demo"
        self.pack.mkdir(parents=True)
        (self.pack / "base.md").write_text("基础标记", encoding="utf-8")
        (self.pack / "first.md").write_text("片段甲", encoding="utf-8")
        (self.pack / "second.md").write_text("片段乙", encoding="utf-8")

    def test_configured_order_reaches_model_request(self) -> None:
        """验证基础提示和配置的片段顺序会进入模型请求。"""
        (self.pack / "pack.toml").write_text(
            'base = "base.md"\nfragments = ["second.md", "first.md"]', encoding="utf-8",
        )
        with patch.dict("os.environ", {PROMPT_PACK_SETTING: "demo"}):
            prompt_sections = load_prompt_pack(self.workspace)
        self.assertEqual(prompt_sections, ("基础标记", "片段乙", "片段甲"))

        response = io.BytesIO(b'{"choices":[{"message":{"content":"answer"}}]}')
        response.headers = HTTPMessage()
        response.headers["Content-Type"] = "application/json"
        memories, documents, sessions = Mock(), Mock(), Mock()
        memories.recent_preferences.return_value = ["偏好标记"]
        documents.search.return_value = [Match("demo.md", Chunk(1, 1, "资料正文标记"))]
        skills = LocalSkills(self.workspace)
        skills.active = Skill("summarize", "技能正文标记")
        conversation = Conversation(
            ModelClient("https://example.invalid/v1", "demo", "test-key"), sessions, None, ToolRegistry(),
            memories=memories, documents=documents, skills=skills, prompt_sections=prompt_sections,
        )
        with patch("stepbot.model.urlopen", return_value=response) as send, patch("stepbot.model.log_model_request"):
            conversation.answer("/docs ask 测试问题")

        body = json.loads(send.call_args.args[0].data)
        system, user = body["messages"]
        self.assertEqual(system["role"], "system")
        labels = (EXTERNAL_CONTENT_GUIDANCE, *prompt_sections, "偏好标记", "document_excerpts", "技能正文标记")
        positions = [system["content"].index(label) for label in labels]
        self.assertEqual(positions, sorted(positions))
        self.assertNotIn("资料正文标记", system["content"])
        self.assertIn("资料正文标记", user["content"])

    def test_missing_or_invalid_pack_is_reported_when_selected(self) -> None:
        """验证选中的提示词包缺失、格式无效或超限时能报告配置错误。"""
        with patch.dict("os.environ", {PROMPT_PACK_SETTING: ""}):
            self.assertEqual(load_prompt_pack(self.workspace), ())
        with patch.dict("os.environ", {PROMPT_PACK_SETTING: "demo"}):
            with self.assertRaisesRegex(ConfigError, "pack.toml"):
                load_prompt_pack(self.workspace)
            manifest = self.pack / "pack.toml"
            for value in ('base = "../base.md"', 'base = "base.md"\nfragments = [123]', "base = ["):
                with self.subTest(value=value), self.assertRaises(ConfigError):
                    manifest.write_text(value, encoding="utf-8")
                    load_prompt_pack(self.workspace)
            manifest.write_text('base = "base.md"\nfragments = ["first.md"]', encoding="utf-8")
            (self.pack / "first.md").write_bytes(b"x" * MAX_PROMPT_BYTES)
            with self.assertRaisesRegex(ConfigError, "64 KiB"):
                load_prompt_pack(self.workspace)
