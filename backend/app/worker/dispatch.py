import uuid
from collections.abc import Callable
from typing import Protocol


class JobDispatcher(Protocol):
    def enqueue(self, job_id: uuid.UUID) -> None: ...


class CeleryDispatcher:
    def enqueue(self, job_id: uuid.UUID) -> None:
        from app.worker.tasks import process_job

        process_job.delay(str(job_id))


class CallbackDispatcher:
    """Führt Jobs über eine Funktion aus (Tests, einfache Setups ohne Broker)."""

    def __init__(self, runner: Callable[[uuid.UUID], None]):
        self._runner = runner

    def enqueue(self, job_id: uuid.UUID) -> None:
        self._runner(job_id)
