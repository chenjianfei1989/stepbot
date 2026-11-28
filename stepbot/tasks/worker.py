"""在独立线程中执行后台问答，并将结果写回任务记录。"""

from collections.abc import Iterator
from contextlib import closing, contextmanager
from threading import Event, Thread

from ..model import ModelClient, ModelError
from ..session import SessionError
from .store import TaskStore


_POLL_SECONDS = 2
_MAX_PROMPT_CHARS = 8000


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
            self._run_task(*claimed)

    def _run_task(self, identifier: int, prompt: str) -> None:
        try:
            outcome = self._generate(identifier, prompt)
            state = "completed"
        except ModelError as error:
            outcome = str(error)
            state = "failed"
        # 写入失败时只重试保存，避免重新向模型发同一个问题。
        while True:
            try:
                self.store.finish(identifier, state, outcome)
                return
            except SessionError:
                if self._stop.wait(_POLL_SECONDS):
                    return

    def _generate(self, identifier: int, prompt: str) -> str:
        chunks: list[str] = []
        with closing(self._model.stream_reply([{"role": "user", "content": prompt}])) as reply:
            for chunk in reply:
                if not isinstance(chunk, str):
                    raise ModelError("后台问答只接受模型返回的文本回复。")
                if not chunk:
                    continue
                if not chunks:
                    try:
                        self.store.mark_receiving(identifier)
                    except SessionError:
                        # 进度更新失败时，继续读取回复并在结束后尝试保存结果。
                        pass
                chunks.append(chunk)
        outcome = "".join(chunks)
        if not outcome.strip():
            raise ModelError("模型服务没有返回文本回复。")
        return outcome
