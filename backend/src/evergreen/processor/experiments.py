from datetime import datetime
from typing import Protocol

from evergreen.domain.changes import StoredEvent
from evergreen.domain.customers import Customer
from evergreen.domain.experiments import Part


class CrashedOnPurposeError(Exception):
    pass


class ExperimentStore(Protocol):
    def count_part(self, part: Part, now: datetime) -> None: ...
    def note_crash(self, part: Part, event: StoredEvent, now: datetime) -> bool: ...


def crash_if_wanted(
    customer: Customer, event: StoredEvent, tries: int, store: ExperimentStore, now: datetime
) -> None:
    experiment = customer.experiment
    if tries > 1 or experiment is None or not experiment.wants_a_crash(now):
        return
    if store.note_crash(Part(customer.id, experiment.id, number=1), event, now):
        raise CrashedOnPurposeError


def part_of(customer: Customer, event: StoredEvent, sent: Part | None) -> Part | None:
    experiment = customer.experiment
    if experiment and experiment.crashed_event_id == event.id:
        return Part(customer.id, experiment.id, number=1)
    return sent if sent and sent.again else None
