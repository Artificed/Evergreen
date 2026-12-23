from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from evergreen.domain.invoices import Invoice, InvoiceStatus
from evergreen.domain.refunds import (
    REFUND_WINDOW,
    NoRefund,
    NoRefundError,
    Refund,
    RefundState,
    check_refund,
    credit_left,
    money_left,
    refund_ends,
    refundable,
    still_paid,
)

PAID_AT = datetime(2027, 1, 12, 9, tzinfo=UTC)
NOW = PAID_AT + timedelta(days=3)
PAID = Invoice(
    id="in_1",
    number="OAKTR9P2-0004",
    subscription_id="sub_1",
    status=InvoiceStatus.PAID,
    unpaid=False,
    finalized_at=PAID_AT,
    reason="subscription_cycle",
    currency="usd",
    total=1000,
    amount_due=1000,
    amount_paid=1000,
    paid_at=PAID_AT,
)


def invoice(**more: Any) -> Invoice:  # noqa: ANN401
    return replace(PAID, **more)


def asked_before(state: RefundState = RefundState.WAITING) -> Refund:
    return Refund("in_1", "OAKTR9P2-0004", 1000, "usd", NOW, "question-1", state)


def reason_of(paid: Invoice, amount: int | None = None, *before: Refund) -> NoRefund:
    with pytest.raises(NoRefundError) as refused:
        check_refund(paid, amount, before, still_paid(paid), NOW)
    return refused.value.reason


def test_the_whole_payment_is_the_usual_refund() -> None:
    assert check_refund(invoice(), None, [], 1000, NOW) == 1000


@pytest.mark.parametrize("cents", [1, 500, 1000])
def test_a_part_of_the_payment_can_be_asked_for(cents: int) -> None:
    assert check_refund(invoice(), cents, [], 1000, NOW) == cents


@pytest.mark.parametrize("cents", [-1, 0, 1001, 50_000])
def test_nobody_gets_more_than_they_paid(cents: int) -> None:
    assert reason_of(invoice(), cents) is NoRefund.TOO_MUCH


def test_what_was_given_back_before_is_not_given_back_again() -> None:
    partly = invoice(refunded=400)
    assert refundable(partly, money_left((partly,), [])) == 600
    assert check_refund(partly, None, [], 600, NOW) == 600
    assert reason_of(partly, 601) is NoRefund.TOO_MUCH
    assert reason_of(invoice(refunded=1000)) is NoRefund.NOTHING_PAID


def test_a_refund_ends_two_weeks_after_the_payment() -> None:
    ends = refund_ends(invoice())
    assert ends == PAID_AT + REFUND_WINDOW
    assert check_refund(invoice(), None, [], 1000, ends - timedelta(seconds=1)) == 1000
    with pytest.raises(NoRefundError) as refused:
        check_refund(invoice(), None, [], 1000, ends)
    assert refused.value.reason is NoRefund.TOO_LATE


def test_there_is_no_refund_without_a_payment() -> None:
    assert reason_of(invoice(amount_paid=0)) is NoRefund.NOTHING_PAID
    assert reason_of(invoice(amount_paid=0, paid_at=None)) is NoRefund.NOTHING_PAID


@pytest.mark.parametrize("state", RefundState)
def test_an_invoice_only_gets_one_request(state: RefundState) -> None:
    assert reason_of(invoice(), None, asked_before(state)) is NoRefund.ALREADY_ASKED


def test_a_request_for_another_invoice_does_not_count() -> None:
    other = replace(asked_before(), invoice_id="in_2")
    assert check_refund(invoice(), None, [other], 1000, NOW) == 1000


TEAM = invoice(id="in_2", total=6000, amount_due=6000, amount_paid=6000)
SMALLER_PLAN = invoice(id="in_3", total=-3064, amount_due=0, amount_paid=0)


def test_credit_is_not_given_back_a_second_time() -> None:
    left = money_left((SMALLER_PLAN, TEAM), [])

    assert credit_left((SMALLER_PLAN, TEAM)) == 3064
    assert refundable(TEAM, left) == left == 2936
    assert money_left((TEAM,), []) == 6000


def test_credit_that_was_used_counts_as_paid() -> None:
    next_month = invoice(id="in_4", amount_due=0, amount_paid=0)
    invoices = (next_month, SMALLER_PLAN, TEAM)

    assert credit_left(invoices) == 2064
    assert money_left(invoices, []) == 3936


def test_a_voided_invoice_gives_its_credit_back() -> None:
    never_paid = invoice(status=InvoiceStatus.VOID, total=6000, amount_due=2936, amount_paid=0)
    invoices = (never_paid, SMALLER_PLAN, TEAM)

    assert credit_left(invoices) == 3064
    assert money_left(invoices, []) == 2936


@pytest.mark.parametrize("state", RefundState)
def test_money_is_only_promised_once(state: RefundState) -> None:
    invoices = (SMALLER_PLAN, TEAM, invoice())
    assert money_left(invoices, []) == 3936

    left = money_left(invoices, [asked_before(state)])

    assert left == (3936 if state is RefundState.REJECTED else 2936)


def test_a_refund_that_the_invoice_shows_too_counts_once() -> None:
    returned = invoice(refunded=1000)
    assert money_left((returned, TEAM), [asked_before(RefundState.REFUNDED)]) == 6000


def test_there_is_never_less_than_nothing_to_give_back() -> None:
    assert refundable(invoice(), -500) == 0
    with pytest.raises(NoRefundError) as refused:
        check_refund(invoice(), None, [], 0, NOW)
    assert refused.value.reason is NoRefund.TOO_MUCH
