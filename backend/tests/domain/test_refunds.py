from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from evergreen.domain.invoices import WITHOUT_A_PLAN, Invoice, InvoiceStatus, Line
from evergreen.domain.refunds import (
    REFUND_WINDOW,
    NoRefund,
    NoRefundError,
    Refund,
    RefundState,
    already_refunded,
    check_refund,
    credit_left,
    decided,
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


def asked_before(
    state: RefundState = RefundState.WAITING, invoice_id: str = "in_1", amount: int = 1000
) -> Refund:
    return Refund(invoice_id, "OAKTR9P2-0004", amount, "usd", NOW, "question-1", state)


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
    assert refundable("in_1", [partly], []) == 600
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
    assert credit_left([SMALLER_PLAN, TEAM]) == 3064
    assert refundable("in_2", [SMALLER_PLAN, TEAM], []) == 2936
    assert refundable("in_2", [TEAM], []) == 6000


def test_credit_that_paid_for_the_next_month_is_still_gone() -> None:
    next_month = invoice(id="in_4", amount_due=0, amount_paid=0)
    invoices = [next_month, SMALLER_PLAN, TEAM]

    assert credit_left(invoices) == 2064
    assert refundable("in_4", invoices, []) == 0
    assert refundable("in_2", invoices, []) == 2936


def test_credit_from_a_month_that_was_paid_with_credit_takes_nothing_more() -> None:
    next_month = invoice(id="in_4", total=3000, amount_due=0, amount_paid=0)
    smaller_again = replace(SMALLER_PLAN, id="in_5", total=-2000)
    invoices = [smaller_again, next_month, SMALLER_PLAN, TEAM]

    assert refundable("in_2", invoices, []) == 2936


def test_credit_that_was_used_up_without_a_plan_still_came_from_the_payment() -> None:
    used_up = invoice(id="in_4", reason=WITHOUT_A_PLAN, total=3064, amount_due=0, amount_paid=0)
    smaller_again = replace(SMALLER_PLAN, id="in_5", total=-2000)

    assert refundable("in_2", [smaller_again, used_up, SMALLER_PLAN, TEAM], []) == 936


def test_a_payment_without_a_plan_can_go_back_too() -> None:
    assert refundable("in_1", [invoice(reason=WITHOUT_A_PLAN)], []) == 1000


def test_credit_counts_against_the_newest_payment_and_not_against_older_months() -> None:
    upgrade = invoice(id="in_2", total=2000, amount_due=2000, amount_paid=2000)
    back = invoice(id="in_3", total=-2000, amount_due=0, amount_paid=0)
    earlier = [invoice(), invoice(id="in_0")]

    assert refundable("in_2", [upgrade, *earlier], []) == 2000
    assert refundable("in_2", [back, upgrade, *earlier], []) == 0
    assert refundable("in_1", [back, upgrade, *earlier], []) == 1000


def test_a_voided_invoice_gives_its_credit_back() -> None:
    never_paid = invoice(status=InvoiceStatus.VOID, total=6000, amount_due=2936, amount_paid=0)
    invoices = [never_paid, SMALLER_PLAN, TEAM]

    assert credit_left(invoices) == 3064
    assert refundable("in_2", invoices, []) == 2936


@pytest.mark.parametrize("state", RefundState)
def test_credit_never_comes_from_a_payment_that_went_back(state: RefundState) -> None:
    upgrade = invoice(id="in_2", total=2000, amount_due=2000, amount_paid=2000)
    credit = invoice(id="in_3", total=-500, amount_due=0, amount_paid=0)
    refund = asked_before(state, "in_2", 2000)

    left = refundable("in_1", [credit, upgrade, invoice()], [refund])

    assert left == (1000 if state is RefundState.REJECTED else 500)


def test_an_invoice_that_is_not_there_has_no_refund() -> None:
    assert refundable("in_9", [invoice()], []) == 0


def test_only_a_request_that_nobody_decided_yet_is_open() -> None:
    requests = [asked_before(state) for state in RefundState]
    assert [each.state for each in decided(requests)] == ["approved", "rejected", "refunded"]


def test_a_refund_that_the_invoice_shows_too_counts_once() -> None:
    returned = invoice(refunded=1000)
    refund = asked_before(RefundState.REFUNDED, amount=400)
    assert refundable("in_1", [replace(returned, refunded=400)], [refund]) == 600
    assert refundable("in_1", [returned], []) == 0


def test_the_refundable_amount_is_never_negative() -> None:
    credit = replace(SMALLER_PLAN, total=-9000)
    assert refundable("in_1", [credit, invoice()], []) == 0
    with pytest.raises(NoRefundError) as refused:
        check_refund(invoice(), None, [], 0, NOW)
    assert refused.value.reason is NoRefund.TOO_MUCH


def month(cents: int) -> Invoice:
    return invoice(id="in_1", total=cents, amount_paid=cents, lines=(Line("Month", cents),))


def changed(number: int, unused: int, rest: int, *more: int) -> Invoice:
    lines = (Line("Unused", -unused), Line("Rest", rest), *(Line("More", each) for each in more))
    total = sum(line.amount for line in lines)
    return invoice(id=f"in_{number}", total=total, amount_paid=max(total, 0), lines=lines)


def refunded(invoice_id: str, amount: int) -> Refund:
    return asked_before(RefundState.REFUNDED, invoice_id, amount)


@pytest.mark.parametrize(
    ("unused", "newest_first", "refunds", "owed"),
    [
        pytest.param(3000, [month(3000)], [], 0, id="nothing went back"),
        pytest.param(3000, [month(3000)], [refunded("in_1", 3000)], 3000, id="all of it"),
        pytest.param(1500, [month(3000)], [refunded("in_1", 3000)], 1500, id="half a month later"),
        pytest.param(1500, [month(3000)], [refunded("in_1", 1000)], 0, id="less than was used"),
        pytest.param(1500, [month(3000)], [refunded("in_1", 2000)], 500, id="more than was used"),
        pytest.param(
            1500,
            [changed(2, unused=500, rest=1500), month(1000)],
            [refunded("in_2", 1000)],
            1000,
            id="an upgrade in the middle of the month",
        ),
        pytest.param(
            1000,
            [changed(2, 3000, 1000, 3000), month(3000)],
            [refunded("in_1", 3000)],
            0,
            id="counted by an earlier change",
        ),
        pytest.param(
            1000,
            [changed(2, unused=3000, rest=1000), month(3000)],
            [refunded("in_1", 1000)],
            1000,
            id="a refund after a smaller plan",
        ),
    ],
)
def test_time_that_was_refunded_is_no_credit(
    unused: int, newest_first: list[Invoice], refunds: list[Refund], owed: int
) -> None:
    assert already_refunded(unused, newest_first, refunds) == owed


def test_a_refund_from_the_dashboard_counts_too() -> None:
    assert already_refunded(3000, [replace(month(3000), refunded=3000)], []) == 3000


def test_a_change_that_was_never_paid_does_not_count() -> None:
    unpaid = replace(changed(2, unused=3000, rest=6000), status=InvoiceStatus.OPEN)
    refunds = [refunded("in_1", 3000)]
    assert already_refunded(3000, [unpaid, month(3000)], refunds) == 3000
