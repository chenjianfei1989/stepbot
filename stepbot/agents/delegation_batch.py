"""并行运行已确认的子任务，保留各自的执行结果。"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from contextvars import copy_context
from dataclasses import replace
from threading import Lock
from typing import TYPE_CHECKING

from ..model import ModelError
from ..tools.types import ToolContext, ToolProposal

if TYPE_CHECKING:
    from .delegation import Assignment


def run_batch(assignments: list["Assignment"], context: ToolContext) -> list[dict[str, object]]:
    """按完成顺序报告状态，按提交顺序交回结果。"""
    approval_lock = Lock()
    budget_lock = Lock()
    approve_tool = context.approve_tool
    reserve_calls = context.reserve_calls

    def approve(proposal: ToolProposal) -> bool:
        """按顺序请求工具审批，避免两个子任务同时打开确认界面。"""
        assert approve_tool is not None
        # 终端一次只显示一个确认框，多个专用 Agent 的确认请求需要排队。
        with approval_lock:
            if context.check_cancelled is not None:
                context.check_cancelled()
            return approve_tool(proposal)

    def reserve(count: int) -> bool:
        """在锁内为子任务预留共享的工具调用额度。"""
        assert reserve_calls is not None
        with budget_lock:
            return reserve_calls(count)

    child_context = replace(
        context, approve_tool=approve if approve_tool is not None else None,
        reserve_calls=reserve if reserve_calls is not None else None,
    )
    results: dict[int, dict[str, object]] = {}
    report = context.report_progress
    with ThreadPoolExecutor(max_workers=len(assignments), thread_name_prefix="stepbot-agent") as workers:
        pending = {}
        for number, assignment in enumerate(assignments, 1):
            if report is not None:
                report(f"子任务 {number}（{assignment.agent.name}）运行中")
            pending[workers.submit(copy_context().run, assignment.run, child_context)] = number, assignment.agent.name
        for future in as_completed(pending):
            number, agent = pending[future]
            try:
                outcome = {"status": "completed", **future.result()}
                status = "已完成"
            except ModelError as error:
                outcome = {"status": "failed", "agent": agent, "error": str(error)}
                status = "失败"
            results[number] = {"id": number, **outcome}
            if report is not None:
                report(f"子任务 {number}（{agent}）{status}")
    return [results[number] for number in range(1, len(assignments) + 1)]
