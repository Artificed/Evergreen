from collections.abc import Iterable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

from tables import Table

from evergreen.domain.changes import Change, StoredEvent, own_change
from evergreen.domain.customers import Customer, Latest, next_state
from evergreen.domain.invoices import Invoice
from evergreen.domain.notifications import payment_received
from evergreen.domain.plans import PRO
from evergreen.domain.records import invoice_record
from evergreen.domain.subscriptions import Status, Subscription

NOW = datetime.now(UTC).replace(microsecond=0)
DAY = timedelta(days=1)


def make_subscription(**more: Any) -> Subscription:  # noqa: ANN401
    base = Subscription(
        id="sub_1",
        status=Status.ACTIVE,
        plan=PRO,
        seats=1,
        created=NOW - 2 * DAY,
        period_start=NOW - 2 * DAY,
        period_end=NOW + 28 * DAY,
    )
    return replace(base, **more)


def make_customer(number: int = 1, expires_at: datetime = NOW + DAY) -> Customer:
    return Customer(f"demo-{number}", f"cus_{number}", f"clock_{number}", expires_at=expires_at)


def save(
    table: Table,
    *subscriptions: Subscription,
    clock: datetime | None = None,
    invoices: Iterable[Invoice] = (),
    customer: Customer | None = None,
) -> None:
    customer = customer or make_customer()
    if table.customer(customer.id, NOW) is None:
        table.register(customer, NOW)
    saved = table.customer(customer.id, NOW)
    assert saved
    event_id = f"evt_{customer.stripe_id}_{saved.version + 1}"
    event = StoredEvent(event_id, "invoice.paid", customer.stripe_id, NOW, NOW, "in_1")
    table.receive([event])
    features = frozenset(each for one in subscriptions for each in one.plan.features)
    latest = Latest(subscriptions, features, clock, tuple(invoices))
    at = NOW + timedelta(seconds=saved.version)
    table.save(Change(event, saved, next_state(latest, NOW), at, latest.invoices))


def send_receipt(table: Table, customer_id: str, invoice: Invoice) -> None:
    customer, receipt = table.customer(customer_id, NOW), payment_received(invoice_record(invoice))
    assert customer
    assert receipt
    table.save_own(own_change(receipt, customer, NOW + timedelta(seconds=customer.version)))
