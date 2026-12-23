import json
from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest
from saved_customers import DAY, NOW, make_customer, make_subscription
from simulated_stripe import make_invoice

from evergreen.domain.changes import Change, OwnEvent, StoredEvent, change_record
from evergreen.domain.customers import Latest, State, next_state
from evergreen.domain.emails import EmailKind
from evergreen.domain.invoices import Invoice, InvoiceStatus
from evergreen.domain.notifications import emails_in
from evergreen.domain.subscriptions import Status, Subscription

TRIAL_ENDS = "customer.subscription.trial_will_end"
TRIAL = make_subscription(
    status=Status.TRIALING, created=NOW - 4 * DAY, period_end=NOW + 3 * DAY, trial_end=NOW + 3 * DAY
)
ENDED = make_subscription(
    status=Status.CANCELED, cancel_reason="cancellation_requested", ended_at=NOW - timedelta(1)
)


def message(
    subscription: Subscription | None = None,
    *invoices: Invoice,
    kind: str = "customer.subscription.updated",
    before: Subscription | None = None,
) -> dict[str, Any]:
    event = StoredEvent("evt_1", kind, "cus_1", NOW, NOW)
    customer = replace(make_customer(), state=State(before))
    after = next_state(Latest((subscription,) if subscription else (), clock=NOW), NOW)
    record = change_record(Change(event, customer, after, NOW, invoices))
    return json.loads(json.dumps(record))  # type: ignore[no-any-return]


def kinds(found: list[OwnEvent]) -> list[EmailKind]:
    return [event.email.kind for event in found if event.email]


def test_each_paid_invoice_gets_an_email_from_the_moment_it_was_paid() -> None:
    first = make_invoice(1, NOW - 30 * DAY, InvoiceStatus.PAID)
    second = replace(make_invoice(2, NOW - 5 * DAY, InvoiceStatus.PAID), paid_at=NOW)

    found = emails_in(message(make_subscription(), second, first))

    assert kinds(found) == [EmailKind.PAYMENT_RECEIVED] * 2
    assert [event.id for event in found] == [
        "email_payment_received_in_2",
        "email_payment_received_in_1",
    ]
    assert [event.at for event in found] == [NOW, NOW - 30 * DAY]


@pytest.mark.parametrize(
    "invoice",
    [
        make_invoice(1, NOW),
        make_invoice(1, NOW, InvoiceStatus.VOID),
        replace(make_invoice(1, NOW, InvoiceStatus.PAID), total=0, amount_due=0, amount_paid=0),
    ],
    ids=["open", "void", "start of a trial"],
)
def test_there_is_no_receipt_without_money(invoice: Invoice) -> None:
    assert emails_in(message(make_subscription(), invoice)) == []


def test_a_trial_ends_three_days_after_its_email() -> None:
    [found] = emails_in(message(TRIAL, kind=TRIAL_ENDS))

    assert (found.type, found.id) == ("email.trial_ending", "email_trial_ending_sub_1")
    assert found.at == NOW
    assert found.email
    assert found.email.kind is EmailKind.TRIAL_ENDING
    assert "$10.00 a month" in found.email.text


def test_a_clock_that_jumped_over_the_trial_still_shows_the_email_with_its_own_day() -> None:
    later = replace(TRIAL, status=Status.ACTIVE, period_end=NOW + 33 * DAY)

    [found] = emails_in(message(later, kind=TRIAL_ENDS))

    assert found.at == NOW


@pytest.mark.parametrize(
    "subscription",
    [
        replace(TRIAL, cancel_at=TRIAL.trial_end),
        replace(TRIAL, status=Status.ACTIVE, trial_end=NOW),
        replace(TRIAL, trial_end=None),
    ],
    ids=["already cancelled", "ended by an upgrade", "no trial"],
)
def test_a_trial_that_will_not_turn_into_a_payment_gets_no_email(
    subscription: Subscription,
) -> None:
    assert emails_in(message(subscription, kind=TRIAL_ENDS)) == []


@pytest.mark.parametrize(
    ("reason", "start"),
    [
        ("payment_failed", "We couldn't charge your card, so your subscription"),
        ("cancellation_requested", "Your subscription"),
        (None, "Your subscription"),
    ],
)
def test_the_end_of_a_subscription_gets_one_email(reason: str | None, start: str) -> None:
    ended = replace(ENDED, cancel_reason=reason)

    [found] = emails_in(message(ended, before=make_subscription()))

    assert found.id == "email_subscription_ended_sub_1"
    assert found.at == ended.ended_at
    assert found.email
    assert found.email.text.startswith(start)


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (ENDED, ENDED),
        (make_subscription(), make_subscription(status=Status.PAST_DUE)),
        (make_subscription(status=Status.INCOMPLETE), replace(ENDED, ended_at=None)),
        (None, None),
    ],
    ids=["already ended", "late", "never started", "no subscription"],
)
def test_nothing_else_about_a_subscription_gets_an_email(
    before: Subscription | None, after: Subscription | None
) -> None:
    assert emails_in(message(after, before=before)) == []
