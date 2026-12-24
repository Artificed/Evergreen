from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from random import SystemRandom
from typing import Protocol
from uuid import uuid4

from evergreen.clock import Clock
from evergreen.domain.customers import Customer
from evergreen.domain.experiments import Experiment, ExperimentKind, Part, PastEvent
from evergreen.domain.plan_changes import Refusal, RefusedError
from evergreen.domain.records import Page, Record

RESENDS = 10
MOST_EVENTS = 50
MOST_EXPERIMENTS = 20
A_BILLING_MONTH = timedelta(days=32)
ENTRIES_AT_ONCE = 100


class Timeline(Protocol):
    def newest(
        self, customer_id: str, kind: str, limit: int, after: str | None = None
    ) -> Page[Record]: ...


class Store(Protocol):
    def save_experiment(self, customer: Customer, experiment: Experiment) -> None: ...


class Queue(Protocol):
    def send_parts(self, group: str, parts: Iterable[tuple[PastEvent, Part]]) -> None: ...


class Marks(Protocol):
    def mark(self, customer: Customer, experiment_id: str) -> None: ...


def check_can_start(customer: Customer, now: datetime) -> None:
    last = customer.experiment
    if customer.clock_id is None:
        raise RefusedError(Refusal.NOT_ALLOWED)
    if customer.moving_to(now):
        raise RefusedError(Refusal.CLOCK_MOVING)
    if last and last.is_running(now):
        raise RefusedError(Refusal.EXPERIMENT_RUNNING)
    if last and last.count >= MOST_EXPERIMENTS:
        raise RefusedError(Refusal.EXPERIMENT_LIMIT)


@dataclass(frozen=True, slots=True)
class Experiments:
    timeline: Timeline
    store: Store
    queue: Queue
    marks: Marks
    clock: Clock

    def start(self, customer: Customer, kind: ExperimentKind) -> Experiment:
        now, last = self.clock(), customer.experiment
        check_can_start(customer, now)
        events = self._events(customer, kind, now)
        experiment = Experiment(
            id=uuid4().hex,
            kind=kind,
            started_at=now,
            sent=len(events) or 1,
            count=last.count + 1 if last else 1,
            event_type=events[0].type if kind is ExperimentKind.RESEND else None,
        )
        self.store.save_experiment(customer, experiment)
        try:
            self._set_off(customer, experiment, events)
        except Exception:
            saved = replace(customer, experiment=experiment)
            self.store.save_experiment(saved, replace(experiment, sent=0))
            raise
        return experiment

    def _events(self, customer: Customer, kind: ExperimentKind, now: datetime) -> list[PastEvent]:
        if kind is ExperimentKind.CRASH:
            return []
        if kind is ExperimentKind.RESEND:
            return self._past_events(customer, now, most=1) * RESENDS
        events = self._past_events(customer, now, most=MOST_EVENTS)
        SystemRandom().shuffle(events)
        return events

    def _set_off(self, customer: Customer, experiment: Experiment, events: list[PastEvent]) -> None:
        if experiment.kind is ExperimentKind.CRASH:
            self.marks.mark(customer, experiment.id)
            return
        again = experiment.kind is ExperimentKind.SHUFFLE
        parts = (
            (event, Part(customer.id, experiment.id, number, again))
            for number, event in enumerate(events, start=1)
        )
        self.queue.send_parts(customer.stripe_id, parts)

    def _past_events(self, customer: Customer, now: datetime, most: int) -> list[PastEvent]:
        since = customer.state.time(now) - A_BILLING_MONTH
        found: dict[str, PastEvent] = {}
        for entry in self._entries(customer):
            if len(found) == most or datetime.fromisoformat(entry["at"]) < since:
                break
            event = entry["event"]
            if event.get("source", "stripe") == "stripe":
                found[entry["id"]] = PastEvent(entry["id"], event["type"])
        if not found:
            raise RefusedError(Refusal.NO_EVENTS)
        return list(found.values())

    def _entries(self, customer: Customer) -> Iterator[Record]:
        position = None
        while True:
            page = self.timeline.newest(customer.id, "TIMELINE", ENTRIES_AT_ONCE, position)
            yield from page.items
            position = page.next_position
            if position is None:
                return
