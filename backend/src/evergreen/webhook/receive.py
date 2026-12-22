from datetime import datetime
from typing import Protocol

from evergreen.domain.events import StripeEvent


class EventStore(Protocol):
    def save(self, event: StripeEvent, received_at: datetime) -> int: ...


class EventQueue(Protocol):
    def send(self, event: StripeEvent) -> None: ...


def receive(event: StripeEvent, store: EventStore, queue: EventQueue, now: datetime) -> int:
    deliveries = store.save(event, now)
    queue.send(event)
    return deliveries
