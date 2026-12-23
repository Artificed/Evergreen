from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from evergreen.api.auth import Caller, Role, caller, only
from evergreen.api.cursors import Cursor, Limit, to_cursor, to_position
from evergreen.api.errors import Problem
from evergreen.api.log import logger
from evergreen.api.models import (
    CustomerDetails,
    CustomerPage,
    CustomerSummary,
    FailedEventPage,
    Redrive,
    TimelinePage,
)
from evergreen.api.services import Repeatable, Used, account
from evergreen.api.views import Everybody, OnlyMe, View
from evergreen.domain.customers import Customer
from evergreen.domain.dead_letters import AlreadyMovingError
from evergreen.domain.workflows import workflows_of

admin = APIRouter(prefix="/v1/admin")

Operator = Annotated[Caller, Depends(only(Role.OPERATOR))]


def view(who: Annotated[Caller, Depends(caller)], used: Used) -> View:
    if Role.OPERATOR in who.groups:
        logger.append_keys(operator=who.id)
        return Everybody(used.store, used.lists, used.dead_letters, used.clock())
    if Role.GUEST in who.groups:
        return OnlyMe(account(who, used), used.lists, used.clock())
    raise Problem("not-allowed")


Shown = Annotated[View, Depends(view)]


CustomerId = Annotated[str, Path(max_length=255)]


def find_customer(customer_id: str, shown: View) -> Customer:
    customer = shown.customer(customer_id)
    if customer is None:
        raise Problem("customer-not-found")
    logger.append_keys(customer=customer.id)
    return customer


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
