from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from saved_customers import DAY, NOW, make_customer, make_subscription
from simulated_stripe import make_invoice

from evergreen.domain.customers import Customer, State
from evergreen.domain.emails import EmailKind
from evergreen.domain.invoices import Invoice, InvoiceStatus, LateInvoice
from evergreen.domain.late_payments import (
    SPARE_TIME,
    Step,
    TooEarlyError,
    Wait,
    is_over,
    late_payment,
    longest_wait,
    step_event,
    still_late,
)
from evergreen.domain.records import Record, invoice_record
from evergreen.domain.subscriptions import Status, Subscription

FAILED = NOW - timedelta(hours=5)
LATE = make_subscription(status=Status.PAST_DUE, late_invoice=LateInvoice("in_2", FAILED))
OPEN = make_invoice(2, FAILED)


def customer(
    time: datetime, subscription: Subscription | None = LATE, *, with_clock: bool = True
) -> Customer:
    demo = make_customer()
    if with_clock:
        return replace(demo, state=State(subscription, clock=time))
    return replace(demo, clock_id=None, expires_at=None, state=State(subscription))


def record(invoice: Invoice = OPEN) -> Record:
    return invoice_record(invoice)


def test_each_step_has_its_own_day() -> None:
    late = late_payment(customer(FAILED), NOW)
    assert late
    assert {step: late.due_at(step) - FAILED for step in Step} == {
        Step.FIRST_EMAIL: timedelta(0),
        Step.REMINDER: 3 * DAY,
        Step.READ_ONLY: 7 * DAY,
    }


@pytest.mark.parametrize(
    "subscription",
    [
        None,
        make_subscription(),
        replace(LATE, status=Status.CANCELED),
        replace(LATE, cancel_at=FAILED + DAY),
        replace(LATE, late_invoice=None),
    ],
    ids=["none", "active", "canceled", "ended in the meantime", "nothing unpaid"],
)
def test_nothing_is_late_without_a_paid_plan_that_is_owed(
    subscription: Subscription | None,
) -> None:
    somebody = customer(FAILED + 2 * DAY, subscription)
    wait = Wait("demo-1", "in_2", Step.READ_ONLY, "token")

    assert late_payment(somebody, NOW) is None
    assert is_over(wait, somebody, NOW)


@pytest.mark.parametrize("step", [Step.REMINDER, Step.READ_ONLY])
def test_a_step_waits_until_the_customers_clock_reaches_its_day(step: Step) -> None:
    due = FAILED + {Step.REMINDER: 3 * DAY, Step.READ_ONLY: 7 * DAY}[step]
    wait = Wait("demo-1", "in_2", step, "token")

    assert not is_over(wait, customer(due - timedelta(seconds=1)), NOW)
    assert is_over(wait, customer(due), NOW)


def test_the_real_time_counts_for_a_customer_without_a_clock() -> None:
    real = customer(NOW, with_clock=False)
    wait = Wait("demo-1", "in_2", Step.REMINDER, "token")

    assert not is_over(wait, real, FAILED + 3 * DAY - timedelta(seconds=1))
    assert is_over(wait, real, FAILED + 3 * DAY)


def test_a_step_is_over_when_another_invoice_is_late_or_the_customer_is_gone() -> None:
    wait = Wait("demo-1", "in_1", Step.REMINDER, "token")

    assert still_late("in_1", customer(FAILED), NOW) is None
    assert is_over(wait, customer(FAILED), NOW)
    assert is_over(wait, None, NOW)


def test_the_longest_wait_ends_a_bit_after_the_demo_account() -> None:
    demo = customer(FAILED)
    late = late_payment(demo, NOW)
    assert late
    assert demo.expires_at

    assert longest_wait(late, Step.REMINDER, demo, NOW) == demo.expires_at + SPARE_TIME - NOW


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (FAILED, 3 * DAY + SPARE_TIME),
        (FAILED + 2 * DAY, DAY + SPARE_TIME),
        (FAILED + 5 * DAY, SPARE_TIME),
    ],
    ids=["right away", "a day before", "too late"],
)
def test_the_longest_wait_of_a_real_customer_ends_a_bit_after_the_day_of_the_step(
    now: datetime, expected: timedelta
) -> None:
    real = customer(now, with_clock=False)
    late = late_payment(real, now)
    assert late

    assert longest_wait(late, Step.REMINDER, real, now) == expected


@pytest.mark.parametrize(
    ("step", "kind", "day"),
    [
        (Step.FIRST_EMAIL, EmailKind.PAYMENT_FAILED, 0),
        (Step.REMINDER, EmailKind.PAYMENT_REMINDER, 3),
        (Step.READ_ONLY, EmailKind.READ_ONLY, 7),
    ],
)
def test_each_step_has_an_email_from_its_own_day(step: Step, kind: EmailKind, day: int) -> None:
    after_a_jump = customer(FAILED + 8 * DAY)
    late = late_payment(after_a_jump, NOW)

    event = step_event(step, record(), late, after_a_jump, NOW)

    assert (event.id, event.at) == (f"late_payment_{step}_in_2", FAILED + day * DAY)
    assert event.email
    assert event.email.kind is kind
    assert "$10.00" in event.email.text


def test_a_real_customer_gets_the_email_when_it_is_sent() -> None:
    now = FAILED + 3 * DAY + timedelta(minutes=2)
    real = customer(now, with_clock=False)

    event = step_event(Step.REMINDER, record(), late_payment(real, now), real, now)

    assert event.at == now


def test_an_email_never_promises_more_days_than_the_subscription_has() -> None:
    ends = customer(FAILED, replace(LATE, cancel_at=FAILED + 2 * DAY))
    late = late_payment(ends, NOW)
    assert late

    assert late.works_until == FAILED + 2 * DAY
    assert replace(late, subscription=LATE).works_until == FAILED + 7 * DAY


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (InvoiceStatus.PAID, "late_payment.paid"),
        (InvoiceStatus.OPEN, "late_payment.ended"),
        (InvoiceStatus.VOID, "late_payment.ended"),
    ],
)
def test_the_workflow_says_why_it_stopped(status: InvoiceStatus, expected: str) -> None:
    now_paid = customer(FAILED + 5 * DAY, make_subscription())
    invoice = record(make_invoice(2, FAILED, status))

    event = step_event(Step.REMINDER, invoice, None, now_paid, NOW)

    assert (event.type, event.at, event.email) == (expected, FAILED + 5 * DAY, None)


def test_a_step_is_never_taken_before_its_day() -> None:
    early = customer(FAILED + 2 * DAY)

    with pytest.raises(TooEarlyError):
        step_event(Step.REMINDER, record(), late_payment(early, NOW), early, NOW)
