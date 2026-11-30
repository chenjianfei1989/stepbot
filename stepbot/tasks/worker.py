"""在独立线程中执行后台问答，并将结果写回任务记录。"""

from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from threading import Event, Thread

from ..logs.runtime_log import log_operation, log_task_change, trace_run
from ..model import ModelClient, ModelError
from ..session import SessionError
from .store import ClaimedTask, TaskStore


_POLL_SECONDS = 2
_HEARTBEAT_SECONDS = 5
_MAX_PROMPT_CHARS = 8000


class _TaskSuperseded(Exception):
    """当前执行已失去租约，需停止读取模型回复。"""


class TaskQueue:
    def __init__(
        self, store: TaskStore, model: ModelClient, profile: str,
        *, claim_task: Callable[[str], ClaimedTask | None] | None = None,
    ) -> None:
        """保存任务依赖和领取方式，并创建工作线程的控制信号。"""
        self.store = store
        self._model = model
        self._profile = profile.lower()
        self._claim_task = store.claim if claim_task is None else claim_task
        self._wake = Event()
        self._stop = Event()
        self.dispatch_error: str | None = None

    @contextmanager
    def running(self) -> Iterator[None]:
        """退出时停止领取，等待当前任务写入结果。"""
        self._stop.clear()
        worker = Thread(target=self._work, name="stepbot-tasks", daemon=True)
        worker.start()
        try:
            yield
        finally:
            self.request_stop()
            worker.join()

    def request_stop(self) -> None:
        """唤醒工作线程并停止领取新任务。"""
        self._stop.set()
        self._wake.set()

    def submit(self, prompt: str) -> int:
        """校验问题、持久化任务并唤醒工作线程，返回任务编号。"""
        if not prompt or len(prompt) > _MAX_PROMPT_CHARS:
            raise SessionError(f"请输入 1 到 {_MAX_PROMPT_CHARS} 个字符作为后台任务的问题。")
        identifier = self.store.add(self._profile, prompt)
        log_task_change("task_submitted", identifier)
        self._wake.set()
        return identifier

    def append(self, identifier: int, instruction: str) -> None:
        """追加说明并让任务重新排队，处理已完成或超长的情况。"""
        if not instruction.strip():
            raise SessionError("请输入要追加的说明。")
        suffix = f"\n\n补充说明：{instruction.strip()}"
        if len(suffix) >= _MAX_PROMPT_CHARS:
            raise SessionError(f"问题与补充说明合计最多 {_MAX_PROMPT_CHARS} 个字符。")
        if not self.store.append(identifier, suffix, _MAX_PROMPT_CHARS):
            if self.store.get(identifier).state not in ("queued", "running"):
                raise SessionError(f"后台任务 T{identifier} 已结束，无法追加说明。")
            raise SessionError(f"问题与补充说明合计最多 {_MAX_PROMPT_CHARS} 个字符。")
        log_task_change("task_appended", identifier)
        self._wake.set()

    def cancel(self, identifier: int) -> None:
        """取消待办或运行中的任务，已取消的任务可以再次请求取消。"""
        if self.store.cancel(identifier):
            log_task_change("task_cancelled", identifier)
        elif self.store.get(identifier).state != "cancelled":
            raise SessionError(f"后台任务 T{identifier} 已结束，无法取消。")

    def _work(self) -> None:
        """持续领取和执行任务，停止时释放尚未开始的领取结果。"""
        while True:
            self._wake.clear()
            if self._stop.is_set():
                return
            try:
                claimed = self._claim_task(self._profile)
            except SessionError as error:
                self.dispatch_error = str(error)
                claimed = None
            else:
                self.dispatch_error = None
            if self._stop.is_set():
                # 停止请求可能在 MySQL 或 RabbitMQ 返回领取结果之前到达。
                if claimed is not None:
                    try:
                        self.store.requeue(claimed)
                    except SessionError:
                        # 无法更新时保留原租约，到期后由下一个进程恢复。
                        pass
                return
            if claimed is None:
                self._wake.wait(_POLL_SECONDS)
                continue
            self._run_task(claimed)

    def _run_task(self, task: ClaimedTask) -> None:
        """为任务建立诊断追踪，并在租约保护下执行和保存。"""
        with trace_run(task_id=task.id), log_operation("task_run") as operation:
            with self._keep_lease(task) as lease_lost:
                operation.status = self._run_claimed_task(task, lease_lost)

    @contextmanager
    def _keep_lease(self, task: ClaimedTask) -> Iterator[Event]:
        """用独立线程续租，模型还在等网络响应时也能续租。"""
        stop = Event()
        lost = Event()

        def heartbeat() -> None:
            """定期续租，发现租约失效时通知答复生成逻辑。"""
            while not stop.wait(_HEARTBEAT_SECONDS):
                try:
                    if not self.store.renew_lease(task):
                        lost.set()
                        return
                except SessionError:
                    # 连接恢复后再判断租约是否仍有效。
                    continue

        worker = Thread(target=heartbeat, name="stepbot-task-heartbeat", daemon=True)
        worker.start()
        try:
            yield lost
        finally:
            stop.set()
            worker.join()

    def _run_claimed_task(self, task: ClaimedTask, lease_lost: Event) -> str:
        """生成任务回复并尝试写回结果，返回供日志使用的执行状态。"""
        try:
            outcome = self._generate(task, lease_lost)
            state = "completed"
        except _TaskSuperseded:
            return "interrupted"
        except ModelError as error:
            outcome = str(error)
            state = "failed"
        # 写入失败时只重试保存，避免重新向模型发同一个问题。
        while not lease_lost.is_set():
            try:
                return state if self.store.finish(task, state, outcome) else "interrupted"
            except SessionError:
                if self._stop.wait(_POLL_SECONDS):
                    return "deferred"
        return "interrupted"

    def _generate(self, task: ClaimedTask, lease_lost: Event) -> str:
        """接收后台模型流中的文字，合并成完整回复。"""
        def check_current() -> None:
            """检查本次执行的租约是否已失效，失效时中止生成。"""
            if lease_lost.is_set():
                raise _TaskSuperseded

        chunks: list[str] = []
        messages = [{"role": "user", "content": task.prompt}]
        with closing(self._model.stream_reply(messages, check_cancelled=check_current)) as reply:
            for chunk in reply:
                if not isinstance(chunk, str):
                    raise ModelError("后台问答只接受模型返回的文本回复。")
                if not chunk:
                    continue
                if not chunks:
                    try:
                        self.store.mark_receiving(task)
                    except SessionError:
                        # 进度更新失败时，继续读取回复并在结束后尝试保存结果。
                        pass
                chunks.append(chunk)
        outcome = "".join(chunks)
        if not outcome.strip():
            raise ModelError("模型服务没有返回文本回复。")
        return outcome
