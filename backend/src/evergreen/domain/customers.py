from dataclasses import dataclass, field
from datetime import datetime

from evergreen.domain.access import FREE_ACCESS, Access, current, decide
from evergreen.domain.invoices import Invoice
from evergreen.domain.plans import Feature
from evergreen.domain.subscriptions import Subscription


class ExpiredCustomerError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Latest:
    subscriptions: tuple[Subscription, ...] = ()
    entitled: frozenset[Feature] = frozenset()
    clock: datetime | None = None
    invoices: tuple[Invoice, ...] = ()


@dataclass(frozen=True, slots=True)
class State:
    subscription: Subscription | None = None
    entitled: frozenset[Feature] = frozenset()
    clock: datetime | None = None
    access: Access = FREE_ACCESS

    def time(self, now: datetime) -> datetime:
        return self.clock or now


@dataclass(frozen=True, slots=True)
class Customer:
    id: str
    stripe_id: str
    clock_id: str | None = None
    expires_at: datetime | None = None
    version: int = 0
    state: State = State()
    invoices: dict[str, str] = field(default_factory=dict)


def next_state(latest: Latest, now: datetime) -> State:
    time = latest.clock or now
    subscription = current(latest.subscriptions, time)
    return State(
        subscription=subscription,
        entitled=latest.entitled,
        clock=latest.clock,
        access=decide(subscription, latest.entitled, time),
    )


def access_now(state: State, now: datetime) -> Access:
    return decide(state.subscription, state.entitled, state.time(now))
