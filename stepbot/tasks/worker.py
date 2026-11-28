"""在独立线程中执行后台问答，并将结果写回任务记录。"""

from collections.abc import Iterator
from contextlib import closing, contextmanager
from threading import Event, Thread
from time import monotonic

from ..model import ModelClient, ModelError
from ..session import SessionError
from .store import ClaimedTask, TaskStore


_POLL_SECONDS = 2
_MAX_PROMPT_CHARS = 8000


class _TaskSuperseded(Exception):
    """当前执行已被取消或被追加说明后的版本替代。"""


class TaskQueue:
    def __init__(self, store: TaskStore, model: ModelClient, profile: str) -> None:
        self.store = store
        self._model = model
        self._profile = profile.lower()
        self._wake = Event()
        self._stop = Event()

    @contextmanager
    def running(self) -> Iterator[None]:
        """退出时停止领取，等待当前任务写入结果。"""
        self._stop.clear()
        worker = Thread(target=self._work, name="stepbot-tasks", daemon=True)
        worker.start()
        try:
            yield
        finally:
            self._stop.set()
            self._wake.set()
            worker.join()

    def submit(self, prompt: str) -> int:
        if not prompt or len(prompt) > _MAX_PROMPT_CHARS:
            raise SessionError(f"请输入 1 到 {_MAX_PROMPT_CHARS} 个字符作为后台任务的问题。")
        identifier = self.store.add(self._profile, prompt)
        self._wake.set()
        return identifier

    def append(self, identifier: int, instruction: str) -> None:
        if not instruction.strip():
            raise SessionError("请输入要追加的说明。")
        suffix = f"\n\n补充说明：{instruction.strip()}"
        if len(suffix) >= _MAX_PROMPT_CHARS:
            raise SessionError(f"问题与补充说明合计最多 {_MAX_PROMPT_CHARS} 个字符。")
        if not self.store.append(identifier, suffix, _MAX_PROMPT_CHARS):
            if self.store.get(identifier).state not in ("queued", "running"):
                raise SessionError(f"后台任务 T{identifier} 已结束，无法追加说明。")
            raise SessionError(f"问题与补充说明合计最多 {_MAX_PROMPT_CHARS} 个字符。")
        self._wake.set()

    def cancel(self, identifier: int) -> None:
        if not self.store.cancel(identifier) and self.store.get(identifier).state != "cancelled":
            raise SessionError(f"后台任务 T{identifier} 已结束，无法取消。")

    def _work(self) -> None:
        while not self._stop.is_set():
            self._wake.clear()
            try:
                claimed = self.store.claim(self._profile)
            except SessionError:
                claimed = None
            if claimed is None:
                self._wake.wait(_POLL_SECONDS)
                continue
            self._run_task(claimed)

    def _run_task(self, task: ClaimedTask) -> None:
        try:
            outcome = self._generate(task)
            state = "completed"
        except _TaskSuperseded:
            return
        except ModelError as error:
            outcome = str(error)
            state = "failed"
        # 写入失败时只重试保存，避免重新向模型发同一个问题。
        while True:
            try:
                self.store.finish(task, state, outcome)
                return
            except SessionError:
                if self._stop.wait(_POLL_SECONDS):
                    return

    def _generate(self, task: ClaimedTask) -> str:
        next_check = 0.0

        def check_current() -> None:
            """流式读取期间定期检查数据库，避免每个片段都访问 MySQL。"""
            nonlocal next_check
            now = monotonic()
            if now < next_check:
                return
            next_check = now + _POLL_SECONDS
            try:
                current = self.store.is_current(task)
            except SessionError:
                # 暂时无法查询时继续读流，写入结果前仍由版本条件保护。
                return
            if not current:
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
