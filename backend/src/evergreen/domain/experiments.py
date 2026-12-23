from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

EXPERIMENT_LASTS = timedelta(minutes=10)


class ExperimentKind(StrEnum):
    CRASH = "crash"
    RESEND = "resend"
    SHUFFLE = "shuffle"


@dataclass(frozen=True, slots=True)
class PastEvent:
    id: str
    type: str


@dataclass(frozen=True, slots=True)
class Part:
    customer_id: str
    experiment_id: str
    number: int
    again: bool = False


@dataclass(frozen=True, slots=True)
class Experiment:
    id: str
    kind: ExperimentKind
    started_at: datetime
    sent: int
    count: int = 1
    event_type: str | None = None
    handled: int = 0
    changed: int = 0
    handled_at: datetime | None = None
    crashed_at: datetime | None = None
    crashed_event_id: str | None = None

    def is_recent(self, now: datetime) -> bool:
        return self.sent > 0 and now < self.started_at + EXPERIMENT_LASTS

    def is_running(self, now: datetime) -> bool:
        return self.is_recent(now) and self.handled < self.sent

    def was_over_before(self, moment: datetime) -> bool:
        return (
            self.handled == self.sent and self.handled_at is not None and self.handled_at < moment
        )

    def wants_a_crash(self, now: datetime) -> bool:
        waits = self.kind is ExperimentKind.CRASH and self.crashed_at is None
        return waits and self.is_running(now)
