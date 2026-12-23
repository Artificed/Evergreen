from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class AlreadyMovingError(Exception):
    pass


class MoveStatus(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    CANCELLING = "cancelling"
    CANCELLED = "cancelled"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class Move:
    status: MoveStatus
    started_at: datetime
    moved: int

    @property
    def is_running(self) -> bool:
        return self.status in {MoveStatus.RUNNING, MoveStatus.CANCELLING}


@dataclass(frozen=True, slots=True)
class QueueState:
    waiting: int
    last_move: Move | None
