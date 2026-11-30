"""验证诊断日志的关联关系、敏感字段排除和终端查询。"""

import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from email.message import Message
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from urllib.error import URLError

import main
from stepbot.agents.delegation_batch import run_batch
from stepbot.conversation.chat import Conversation
from stepbot.logs.runtime_log import log_operation, read_events, trace_run
from stepbot.model import ModelClient, ModelError
from stepbot.tasks.store import ClaimedTask
from stepbot.tasks.worker import TaskQueue
from stepbot.tools import CALCULATOR, ToolRegistry
from stepbot.tools.types import ToolContext


def model_response(message):
    """用给定响应消息构造可供 HTTP 客户端读取的测试响应。"""
    response = io.BytesIO(json.dumps({"choices": [{"message": message}]}).encode())
    response.headers = Message()
    response.headers["Content-Type"] = "application/json"
    return response


class RuntimeLogTests(unittest.TestCase):
    def setUp(self):
        """将运行日志指向临时文件，并准备测试模型客户端。"""
        workspace = Path(self.enterContext(TemporaryDirectory()))
        self.path = workspace / "runtime.jsonl"
        self.enterContext(patch("stepbot.logs.runtime_log.RUNTIME_LOG", self.path))
        self.enterContext(patch("stepbot.model.log_model_request"))
        self.model = ModelClient("https://private-endpoint.invalid", "private-model", "private-api-key")

    def test_cli_finds_the_model_and_tool_in_one_trace_without_payloads(self):
        """验证终端能查到同一追踪中的模型与工具事件，且日志不含请求正文。"""
        model_call = {"id": "private-call-id", "function": {
            "name": "calculator",
            "arguments": '{"left":"4217","right":"1","operation":"add"}',
        }}
        session = "a" * 32
        sessions = Mock(load=Mock(return_value=[]))
        conversation = Conversation(self.model, sessions, session, ToolRegistry(CALCULATOR))
        with patch("stepbot.model.urlopen", side_effect=[
            model_response({"tool_calls": [model_call]}), model_response({"content": "private-reply"}),
        ]):
            self.assertEqual(conversation.answer("private-user-question"), "private-reply")
        records = read_events(session)
        self.assertEqual([record["event"] for record in records], ["model_request", "tool_call", "model_request"])
        self.assertEqual({record["status"] for record in records}, {"completed"})
        trace = records[0]["trace_id"]
        self.assertEqual({record["trace_id"] for record in records}, {trace})
        self.assertEqual(records[1]["tool"], "calculator")
        self.assertEqual(len({record["id"] for record in records}), 3)
        base_fields = {"timestamp", "event", "status", "id", "trace_id", "duration_ms", "session_id"}
        self.assertEqual([set(record) for record in records], [base_fields, base_fields | {"tool"}, base_fields])
        for value in ("private-", '"4217"', '"4218"', "arguments", "messages", "Authorization"):
            self.assertNotIn(value, self.path.read_text(encoding="utf-8"))

        with (
            patch.object(sys, "argv", ["main.py", "--diagnose", trace]),
            patch("stepbot.cli.app.SessionStore", side_effect=AssertionError("不应连接数据库")),
            patch.object(ModelClient, "from_env", side_effect=AssertionError("不应加载模型")),
            redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(main.main(), 0)
        self.assertEqual([json.loads(line) for line in output.getvalue().splitlines()], records)

    def test_task_failure_logs_status_and_associates_the_model_request(self):
        """验证后台模型失败时写入失败状态，并把模型请求关联到任务。"""
        store = Mock()
        store.add.return_value = 41
        queue = TaskQueue(store, self.model, "default")
        queue.submit("private-task-prompt")
        with patch("stepbot.model.urlopen", side_effect=URLError("private-network-details")):
            queue._run_task(ClaimedTask(41, 1, "private-task-prompt"))
        events = read_events("T41")
        self.assertEqual([event["event"] for event in events], ["task_submitted", "model_request", "task_run"])
        self.assertEqual([event["status"] for event in events], ["completed", "failed", "failed"])
        self.assertEqual(events[1]["parent_id"], events[2]["id"])
        self.assertEqual(events[1]["trace_id"], events[2]["trace_id"])
        self.assertNotIn("private-", self.path.read_text(encoding="utf-8"))

    def test_parallel_workers_inherit_the_delegating_operation_context(self):
        """验证并行子线程能够继承发起委派的追踪上下文。"""
        def run(_context):
            """在子线程中写入一次模拟模型请求记录。"""
            with log_operation("model_request"):
                return {"agent": "math", "reply": "完成"}

        assignment = Mock(run=run, agent=Mock())
        assignment.agent.name = "math"
        with trace_run(session_id="b" * 32), log_operation("tool_call", tool_name="delegate_tasks"):
            run_batch([assignment, assignment], ToolContext(wait=lambda seconds: None, approve_tool=None))
        first, second, parent = read_events("b" * 32)
        self.assertEqual(first["trace_id"], second["trace_id"])
        self.assertEqual(first["parent_id"], parent["id"])
        self.assertEqual(second["parent_id"], parent["id"])

    def test_logging_unavailable_does_not_fail_a_model_request(self):
        """验证日志路径无法写入时，模型请求仍能获得回复。"""
        self.path.mkdir()
        with patch("stepbot.model.urlopen", return_value=model_response({"content": "回复"})):
            self.assertEqual(list(self.model.stream_reply([])), ["回复"])
