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
from evergreen.api.services import Repeatable, ServicesDep, account
from evergreen.api.views import GuestView, OperatorView, View
from evergreen.domain.customers import Customer
from evergreen.domain.dead_letters import AlreadyMovingError
from evergreen.domain.workflows import workflows_of
from evergreen.log import logger

admin = APIRouter(prefix="/v1/admin", tags=["Operator page"])


def get_view(who: Anybody, services: ServicesDep) -> View:
    if Role.OPERATOR in who.groups:
        logger.append_keys(operator=who.id)
        return OperatorView(services.store, services.lists, services.dead_letters, services.clock())
    return GuestView(account(who, services), services.store, services.lists, services.clock())


ViewDep = Annotated[View, Depends(get_view)]


CustomerId = Annotated[str, Path(max_length=255)]


def require_customer(customer: Customer | None) -> Customer:
    if customer is None:
        raise Problem("customer-not-found")
    logger.append_keys(customer_id=customer.id)
    return customer


def find_customer(customer_id: str, view: View) -> Customer:
    return require_customer(view.customer(customer_id))


def any_customer(customer_id: CustomerId, who: Operator, services: ServicesDep) -> Customer:
    logger.append_keys(operator=who.id)
    return require_customer(services.store.customer(customer_id, services.clock()))


@admin.get("/customers", summary="List or search the customers")
def admin_customers(
    view: ViewDep,
    services: ServicesDep,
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
    now = services.clock()
    if search:
        found = view.search(search)
        items = [CustomerSummary.of(found, now)] if found else []
        return CustomerPage(items=items, next_cursor=None)
    page = view.customers(limit, to_position(cursor))
    return CustomerPage(
        items=[CustomerSummary.of(customer, now) for customer in page.items],
        next_cursor=to_cursor(page.next_position),
    )


@admin.get("/customers/{customer_id}", summary="Get a customer and the workflows of late payments")
def admin_customer(
    customer_id: CustomerId, view: ViewDep, services: ServicesDep
) -> CustomerDetails:
    customer = find_customer(customer_id, view)
    workflows = workflows_of(
        customer, services.waits.steps(customer.id), services.late_payments.find
    )
    return CustomerDetails.of(customer, workflows, services.clock())


@admin.get("/customers/{customer_id}/timeline", summary="List what happened to a customer")
def admin_timeline(
    customer_id: CustomerId,
    view: ViewDep,
    services: ServicesDep,
    limit: Limit = 20,
    cursor: Cursor = None,
) -> TimelinePage:
    customer = find_customer(customer_id, view)
    page = services.store.newest(customer.id, "TIMELINE", limit, to_position(cursor))
    return TimelinePage.model_validate(
        {"items": page.items, "next_cursor": to_cursor(page.next_position)}
    )


@admin.get("/dead-letters", summary="List the events that failed")
def dead_letters(view: ViewDep, limit: Limit = 20, cursor: Cursor = None) -> FailedEventPage:
    page = view.failed_events(limit, to_position(cursor))
    return FailedEventPage.of(page.items, to_cursor(page.next_position), view.queue())


@admin.post(
    "/dead-letters/redrive",
    summary="Send the failed events back",
    status_code=HTTPStatus.ACCEPTED,
)
def redrive(who: Operator, services: ServicesDep, once: Repeatable) -> Redrive:
    logger.append_keys(operator=who.id)

    def send_back() -> Redrive:
        waiting = services.dead_letters.waiting()
        try:
            services.dead_letters.send_back()
        except AlreadyMovingError:
            raise Problem("redrive-running") from None
        logger.info("Sent the failed events back", extra={"events": waiting})
        return Redrive(events=waiting)

    return once.run("redrive", who.id, send_back, Redrive)


@admin.get("/requests", summary="List the questions and refunds that wait for a person")
def admin_requests(view: ViewDep, limit: Limit = 20, cursor: Cursor = None) -> RequestPage:
    page = view.requests(limit, to_position(cursor, REQUEST_POSITION))
    return RequestPage(
        items=list(map(WaitingRequest.of, page.items)), next_cursor=to_cursor(page.next_position)
    )


@admin.get("/health", summary="Get the health of the site and the corrected accounts")
def admin_health(who: Operator, services: ServicesDep) -> SiteHealth:
    logger.append_keys(operator=who.id)
    reports = services.reports
    return SiteHealth.of(reports.health(), reports.comparison(), for_operators=True)


@admin.post(
    "/customers/{customer_id}/refunds/{invoice_id}/decision",
    summary="Approve or reject a refund",
)
def decide_refund(
    customer: Annotated[Customer, Depends(any_customer)],
    invoice_id: SavedId,
    wanted: OperatorDecision,
    services: ServicesDep,
    once: Repeatable,
) -> RefundRequest:
    def decide() -> RefundRequest:
        decided = services.refunds.decide(
            customer, invoice_id, approved=wanted.approved, note=wanted.note
        )
        logger.info("Decided about a refund", extra={"approved": wanted.approved})
        return RefundRequest.of(decided)

    owner = f"{customer.id} {invoice_id}"
    return once.run("operator-decides-refund", owner, decide, RefundRequest, wanted)


@admin.post(
    "/customers/{customer_id}/questions/{question_id}/answer",
    summary="Answer a question",
)
def answer_question(
    customer: Annotated[Customer, Depends(any_customer)],
    question_id: SavedId,
    wanted: PersonAnswer,
    services: ServicesDep,
    once: Repeatable,
) -> AssistantQuestion:
    def send() -> AssistantQuestion:
        return as_answer(services.questions.answer(customer, question_id, wanted.text))

    owner = f"{customer.id} {question_id}"
    return once.run("operator-answers-question", owner, send, AssistantQuestion, wanted)
