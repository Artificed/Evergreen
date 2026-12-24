from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from time import monotonic, sleep
from typing import Protocol
from uuid import uuid4

from evergreen.clock import Clock
from evergreen.domain.demo import day_of
from evergreen.domain.plans import Feature
from evergreen.domain.records import Record

DELIVERIES = 2
APPLIED_WITHIN_SECONDS = 60
PAUSE_SECONDS = 1
SHORTEST_SESSION = timedelta(hours=1)
CLOCK_ARRIVED = "test_helpers.test_clock.ready"


class CanaryError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Session:
    token: str = field(repr=False)
    cookies: Mapping[str, str] = field(repr=False)


@dataclass(frozen=True, slots=True)
class Account:
    customer_id: str
    started_at: datetime
    expires_at: datetime
    cookies: Mapping[str, str] = field(repr=False)
    heard_from_stripe: bool = False


@dataclass(frozen=True, slots=True)
class Checked:
    customer_id: str
    seconds: float


class Site(Protocol):
    def start(self) -> tuple[Record, Session]: ...
    def come_back(self, cookies: Mapping[str, str]) -> Session | None: ...
    def skip_a_day(self, token: str) -> None: ...
    def ask(self, method: str, path: str, token: str) -> Record: ...


class Events(Protocol):
    def deliver(self, event: Record) -> None: ...


class Accounts(Protocol):
    def last(self) -> Account | None: ...
    def save(self, account: Account) -> None: ...
    def note_stripe(self, account: Account) -> None: ...


@dataclass(frozen=True, slots=True)
class Canary:
    site: Site
    events: Events
    accounts: Accounts
    clock: Clock
    api_version: str
    stripe_is_connected: bool

    def check(self) -> Checked:
        account, token = self._log_in()
        if self.stripe_is_connected and not account.heard_from_stripe:
            self.site.skip_a_day(token)
            self._wait_for(token, "Stripe's event about the skipped day", type_is(CLOCK_ARRIVED))
            self.accounts.note_stripe(account)
        seconds = self._send_an_event(account, token)
        access = self.site.ask("GET", f"/v1/access/{Feature.ANALYTICS}", token)
        if access["allowed"]:
            raise CanaryError("A free account can use something that only paid plans have.")
        return Checked(account.customer_id, seconds)

    def _log_in(self) -> tuple[Account, str]:
        now, account = self.clock(), self.accounts.last()
        if account is None or day_of(account.started_at) < day_of(now):
            return self._start(now)
        session = self.site.come_back(account.cookies)
        if session:
            account = replace(account, cookies=session.cookies)
            self.accounts.save(account)
            return account, session.token
        if now - account.started_at < SHORTEST_SESSION:
            raise CanaryError("The session of a new demo account is already over.")
        return self._start(now)

    def _start(self, now: datetime) -> tuple[Account, str]:
        demo, session = self.site.start()
        ends = datetime.fromisoformat(demo["expires_at"])
        account = Account(demo["customer_id"], now, ends, session.cookies)
        self.accounts.save(account)
        return account, session.token

    def _send_an_event(self, account: Account, token: str) -> float:
        customer = self.site.ask("GET", f"/v1/admin/customers/{account.customer_id}", token)
        event = {
            "id": f"evt_canary_{uuid4().hex}",
            "object": "event",
            "type": "customer.updated",
            "api_version": self.api_version,
            "created": int(self.clock().timestamp()),
            "livemode": False,
            "data": {"object": {"id": customer["stripe_id"], "object": "customer"}},
        }
        started = monotonic()
        for _ in range(DELIVERIES):
            self.events.deliver(event)
        applied = self._wait_for(token, "An event", lambda entry: entry["id"] == event["id"])
        if applied > 1:
            raise CanaryError(f"An event was applied {applied} times.")
        return monotonic() - started

    def _wait_for(self, token: str, what: str, wanted: Callable[[Record], bool]) -> int:
        deadline = monotonic() + APPLIED_WITHIN_SECONDS
        while monotonic() < deadline:
            timeline = self.site.ask("GET", "/v1/timeline", token)["items"]
            if found := sum(map(wanted, timeline)):
                return found
            sleep(PAUSE_SECONDS)
        raise CanaryError(f"{what} wasn't applied within {APPLIED_WITHIN_SECONDS} seconds.")


def type_is(event_type: str) -> Callable[[Record], bool]:
    return lambda entry: entry["event"]["type"] == event_type
