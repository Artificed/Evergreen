from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, Request

from evergreen.adapters.cognito_users import CognitoUsers
from evergreen.adapters.health_table import HealthTable
from evergreen.adapters.lists import Lists
from evergreen.adapters.login_page import LoginPage
from evergreen.adapters.question_table import QuestionTable
from evergreen.adapters.sqs import DeadLetterQueue
from evergreen.adapters.step_functions import LatePayments
from evergreen.adapters.wait_table import WaitTable
from evergreen.api.auth import Guest
from evergreen.api.demo import DemoAccounts
from evergreen.api.demo_controls import DemoControls
from evergreen.api.errors import Problem
from evergreen.api.experiments import Experiments
from evergreen.api.idempotency import Once, SavedAnswers
from evergreen.api.questions import Questions
from evergreen.api.refunds import Refunds
from evergreen.api.subscriptions import Subscriptions
from evergreen.clock import Clock
from evergreen.domain.customers import Customer
from evergreen.domain.demo import day_of, visitor
from evergreen.log import logger


@dataclass(frozen=True, slots=True)
class Services:
    accounts: DemoAccounts
    controls: DemoControls
    experiments: Experiments
    subscriptions: Subscriptions
    questions: Questions
    refunds: Refunds
    store: QuestionTable
    lists: Lists
    waits: WaitTable
    late_payments: LatePayments
    dead_letters: DeadLetterQueue
    reports: HealthTable
    users: CognitoUsers
    login_page: LoginPage
    saved_answers: SavedAnswers
    visitor_secret: Callable[[], str]
    clock: Clock


def get_services(request: Request) -> Services:
    found: Services = request.app.state.services
    return found


ServicesDep = Annotated[Services, Depends(get_services)]


def account(guest: Guest, services: ServicesDep) -> Customer:
    logger.append_keys(customer_id=guest.id)
    customer = services.store.customer(guest.id, services.clock())
    if customer is None:
        raise Problem("account-gone")
    return customer


Account = Annotated[Customer, Depends(account)]


def visitor_id(request: Request, services: ServicesDep) -> str:
    address = request.client.host if request.client else "0.0.0.0"  # noqa: S104
    return visitor(address, services.visitor_secret(), day_of(services.clock()))


Visitor = Annotated[str, Depends(visitor_id)]


def once(
    request: Request,
    services: ServicesDep,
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
    return Once(services.saved_answers, key, request.scope.get("aws.context"))


Repeatable = Annotated[Once, Depends(once)]
