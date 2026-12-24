from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Protocol

from fastapi import Depends, Header, Request

from evergreen.adapters.cognito_users import Tokens
from evergreen.adapters.login_page import LoginTry
from evergreen.api.auth import Guest
from evergreen.api.demo import DemoAccounts
from evergreen.api.demo_controls import DemoControls
from evergreen.api.errors import Problem
from evergreen.api.experiments import Experiments
from evergreen.api.once import Answers, Once
from evergreen.api.questions import Questions
from evergreen.api.subscriptions import Subscriptions
from evergreen.api.views import Customers, DeadLetters, Lists
from evergreen.domain.customers import Customer
from evergreen.domain.demo import day_of, visitor
from evergreen.domain.health import Health
from evergreen.domain.late_payments import Step
from evergreen.domain.reconciliation import Report
from evergreen.domain.records import Page, Record
from evergreen.domain.workflows import Run
from evergreen.log import logger


class Store(Customers, Protocol):
    def newest(
        self, customer_id: str, kind: str, limit: int, after: str | None = None
    ) -> Page[Record]: ...


class Users(Protocol):
    def sign_in(self, customer_id: str) -> Tokens: ...
    def refresh(self, token: str) -> Tokens: ...


class Logins(Protocol):
    def address(self, login: LoginTry) -> str: ...
    def logout_address(self) -> str: ...
    def finish(self, code: str, login: LoginTry) -> Tokens: ...
    def refresh(self, token: str) -> Tokens: ...
    def end(self, token: str) -> None: ...


class Waits(Protocol):
    def steps(self, customer_id: str) -> dict[str, Step]: ...


class Reports(Protocol):
    def health(self) -> Health | None: ...
    def comparison(self) -> Report | None: ...


class Runs(Protocol):
    def find(self, invoice_id: str) -> Run | None: ...


@dataclass(frozen=True, slots=True)
class Services:
    accounts: DemoAccounts
    controls: DemoControls
    experiments: Experiments
    subscriptions: Subscriptions
    questions: Questions
    store: Store
    lists: Lists
    waits: Waits
    late_payments: Runs
    dead_letters: DeadLetters
    reports: Reports
    users: Users
    login_page: Logins
    answers: Answers
    visitor_secret: Callable[[], str]
    clock: Callable[[], datetime]


def services(request: Request) -> Services:
    found: Services = request.app.state.services
    return found


Used = Annotated[Services, Depends(services)]


def account(guest: Guest, used: Used) -> Customer:
    logger.append_keys(customer_id=guest.id)
    customer = used.store.account(guest.id, used.clock())
    if customer is None:
        raise Problem("account-gone")
    return customer


Account = Annotated[Customer, Depends(account)]


def visitor_id(request: Request, used: Used) -> str:
    address = request.client.host if request.client else "0.0.0.0"  # noqa: S104
    return visitor(address, used.visitor_secret(), day_of(used.clock()))


Visitor = Annotated[str, Depends(visitor_id)]


def once(
    request: Request,
    used: Used,
    key: Annotated[
        str | None,
        Header(
            alias="Idempotency-Key",
            min_length=16,
            max_length=255,
            pattern=r"^[\x21-\x7e]+$",
            description="A random value. The same key gets the same answer again for 24 hours.",
        ),
    ] = None,
) -> Once:
    return Once(used.answers, key, request.scope.get("aws.context"))


Repeatable = Annotated[Once, Depends(once)]
