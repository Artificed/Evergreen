from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from evergreen.api.auth import Anybody, Operator, Role
from evergreen.api.cursors import REQUEST_POSITION, Cursor, Limit, to_cursor, to_position
from evergreen.api.errors import Problem
from evergreen.api.health import SiteHealth
from evergreen.api.models import (
    AssistantQuestion,
    CustomerDetails,
    CustomerPage,
    CustomerSummary,
    FailedEventPage,
    OperatorDecision,
    PersonAnswer,
    Redrive,
    RefundRequest,
    RequestPage,
    TimelinePage,
    WaitingRequest,
)
from evergreen.api.routes import SavedId, as_answer
from evergreen.api.services import Repeatable, Used, account
from evergreen.api.views import Everybody, OnlyMe, View
from evergreen.domain.customers import Customer
from evergreen.domain.dead_letters import AlreadyMovingError
from evergreen.domain.workflows import workflows_of
from evergreen.log import logger

admin = APIRouter(prefix="/v1/admin")


def view(who: Anybody, used: Used) -> View:
    if Role.OPERATOR in who.groups:
        logger.append_keys(operator=who.id)
        return Everybody(used.store, used.lists, used.dead_letters, used.clock())
    return OnlyMe(account(who, used), used.store, used.lists, used.clock())


Shown = Annotated[View, Depends(view)]


CustomerId = Annotated[str, Path(max_length=255)]


def existing(customer: Customer | None) -> Customer:
    if customer is None:
        raise Problem("customer-not-found")
    logger.append_keys(customer_id=customer.id)
    return customer


def find_customer(customer_id: str, shown: View) -> Customer:
    return existing(shown.customer(customer_id))


def any_customer(customer_id: CustomerId, who: Operator, used: Used) -> Customer:
    logger.append_keys(operator=who.id)
    return existing(used.store.account(customer_id, used.clock()))


@admin.get("/customers")
def admin_customers(
    shown: Shown,
    used: Used,
    search: Annotated[
        str | None,
        Query(
            max_length=255,
            description="The ID of a customer, here or at Stripe, or the ID of its test clock",
        ),
    ] = None,
    limit: Limit = 20,
    cursor: Cursor = None,
) -> CustomerPage:
    now = used.clock()
    if search:
        found = shown.search(search)
        items = [CustomerSummary.of(found, now)] if found else []
        return CustomerPage(items=items, next_cursor=None)
    page = shown.customers(limit, to_position(cursor))
    return CustomerPage(
        items=[CustomerSummary.of(customer, now) for customer in page.items],
        next_cursor=to_cursor(page.next_position),
    )


@admin.get("/customers/{customer_id}")
def admin_customer(customer_id: CustomerId, shown: Shown, used: Used) -> CustomerDetails:
    customer = find_customer(customer_id, shown)
    workflows = workflows_of(customer, used.waits.steps(customer.id), used.late_payments.find)
    return CustomerDetails.of(customer, workflows, used.clock())


@admin.get("/customers/{customer_id}/timeline")
def admin_timeline(
    customer_id: CustomerId, shown: Shown, used: Used, limit: Limit = 20, cursor: Cursor = None
) -> TimelinePage:
    customer = find_customer(customer_id, shown)
    page = used.store.newest(customer.id, "TIMELINE", limit, to_position(cursor))
    return TimelinePage.read({"items": page.items, "next_cursor": to_cursor(page.next_position)})


@admin.get("/dead-letters")
def dead_letters(shown: Shown, limit: Limit = 20, cursor: Cursor = None) -> FailedEventPage:
    page = shown.failed_events(limit, to_position(cursor))
    return FailedEventPage.of(page.items, to_cursor(page.next_position), shown.queue())


@admin.post("/dead-letters/redrive", status_code=HTTPStatus.ACCEPTED)
def redrive(who: Operator, used: Used, once: Repeatable) -> Redrive:
    logger.append_keys(operator=who.id)

    def send_back() -> Redrive:
        waiting = used.dead_letters.waiting()
        try:
            used.dead_letters.send_back()
        except AlreadyMovingError:
            raise Problem("redrive-running") from None
        logger.info("Sent the failed events back", extra={"events": waiting})
        return Redrive(events=waiting)

    return once.run("redrive", who.id, send_back, Redrive)


@admin.get("/requests")
def admin_requests(shown: Shown, limit: Limit = 20, cursor: Cursor = None) -> RequestPage:
    page = shown.requests(limit, to_position(cursor, REQUEST_POSITION))
    return RequestPage(
        items=list(map(WaitingRequest.of, page.items)), next_cursor=to_cursor(page.next_position)
    )


@admin.get("/health")
def admin_health(shown: Shown, used: Used) -> SiteHealth:
    return SiteHealth.of(used.reports.health(), used.reports.comparison(), shown.may_see)


@admin.post("/customers/{customer_id}/refunds/{invoice_id}/decision")
def decide_refund(
    customer: Annotated[Customer, Depends(any_customer)],
    invoice_id: SavedId,
    wanted: OperatorDecision,
    used: Used,
    once: Repeatable,
) -> RefundRequest:
    def decide() -> RefundRequest:
        decided = used.questions.decide(
            customer, invoice_id, approved=wanted.approved, note=wanted.note
        )
        logger.info("Decided about a refund", extra={"approved": wanted.approved})
        return RefundRequest.of(decided)

    owner = f"{customer.id} {invoice_id}"
    return once.run("operator-decides-refund", owner, decide, RefundRequest, wanted)


@admin.post("/customers/{customer_id}/questions/{question_id}/answer")
def answer_question(
    customer: Annotated[Customer, Depends(any_customer)],
    question_id: SavedId,
    wanted: PersonAnswer,
    used: Used,
    once: Repeatable,
) -> AssistantQuestion:
    def send() -> AssistantQuestion:
        return as_answer(used.questions.answer(customer, question_id, wanted.text))

    owner = f"{customer.id} {question_id}"
    return once.run("operator-answers-question", owner, send, AssistantQuestion, wanted)
