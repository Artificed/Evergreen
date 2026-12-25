from dataclasses import replace
from datetime import timedelta

import pytest

from accounts import (
    ACCOUNTS,
    CHANGED,
    PRO_MONTH,
    RENEWED,
    STARTED,
    TRIAL,
    account,
    changed,
    on,
    paid,
    plan,
    sent,
)
from evergreen.assistant.facts import MAX_LISTED_EVENTS, MAX_LISTED_INVOICES, facts
from evergreen.domain.accounts import Account
from evergreen.domain.customers import State
from evergreen.domain.invoices import DueInvoice, InvoiceStatus, Line
from evergreen.domain.plan_changes import ALREADY_REFUNDED
from evergreen.domain.plans import PRO, TEAM
from evergreen.domain.refunds import RefundState
from evergreen.domain.subscriptions import Status, Subscription

ACTIVE = plan(PRO, "2027-01-12", "2027-02-12")


@pytest.mark.parametrize(
    ("name", "sentence"),
    [
        ("new", "The plan is Free. It costs nothing and has 3 projects."),
        ("new", "There was never a paid plan."),
        ("new", "Nothing was charged so far."),
        ("new", "There are no invoices."),
        ("new", "Nothing happened yet."),
        ("trial", "It's in the free trial until 16 January 2027, so nothing was paid for it yet."),
        ("trial", "The first payment of $10.00 is on 16 January 2027."),
        ("trial", "If the customer cancels today, nothing is charged."),
        ("pro", "Today is 20 January 2027."),
        ("pro", "The plan is Pro with 1 seat for $10.00 a month."),
        ("pro", "It isn't cancelled."),
        ("pro", "The next payment of $10.00 is on 12 February 2027."),
        ("pro", "If nothing changes, 12 months cost $120.00."),
        ("pro", "If the customer cancels today, nothing more is charged."),
        ("pro", "All payments so far are $30.00 in total."),
        ("pro", "Every payment has its own invoice for its own reason, so nothing was paid twice."),
        ("pro", "A refund of up to $10.00 is possible until 26 January 2027."),
        ("pro", "A refund was possible until 26 December 2026 and isn't anymore."),
        ("upgraded", "The last payment was $13.55 on 13 January 2027, for invoice BIRCH2KD-0003."),
        ("upgraded", "from 13 January 2027 for the change from Pro to Team with 5 seats: $13.55"),
        ("credit", "from 20 January 2027 for the change from Team with 10 seats to Pro: a credit"),
        ("upgraded", "  - Unused time on Pro after 13 Jan 2027: -$6.77"),
        ("upgraded", "  - So it's $20.32 for the rest of the month at the new price, minus $6.77"),
        ("upgraded", "- 13 January 2027: The plan changed from Pro to Team"),
        ("cancelled", "The plan was cancelled, so nothing more is charged."),
        ("cancelled", '- Stay on Pro: the button "Keep Pro" on the account page.'),
        ("cancelled", "- 14 January 2027: The plan was set to end on 28 January 2027"),
        ("late", "The payment of $60.00 for invoice CEDAR5TW-0003 failed on 10 January 2027"),
        ("late", "Everything works until 17 January 2027. After that the account is read only"),
        ("late", "If it's never paid, the plan ends and the account moves to Free."),
        ("read_only", "If it's never paid, the plan ends and the account moves to Free."),
        ("late", '- Pay, also with another card: the button "Fix your card" on the account page.'),
        ("late", '- Change or cancel Team: press "Fix your card" first.'),
        ("late", "- 10 January 2027: A payment failed"),
        (
            "read_only",
            "The account is read only since 9 January 2027, so nothing on it",
        ),
        (
            "read_only",
            "All projects are still there to look at, but none of them can be worked on.",
        ),
        ("credit", "A credit of $30.64 is left from an earlier change."),
        ("new", "Today is 12 January 2027. The ID of this account is demo-41."),
        ("credit", "With the credit of $30.64, the next payment on 8 February 2027 is $0.00."),
        ("credit", "After that payment, $20.64 of the credit is left."),
        ("credit", "The credit is used up with the payment on 8 May 2027. That one is $9.36,"),
        ("credit", "The credit pays $30.64 of that, so $89.36 is charged."),
        ("credit", "After cancelling, it stays on the account and pays for a new plan there."),
        ("credit_after_pro", "The plan is Free. It costs nothing and has 3 projects."),
        ("credit_after_pro", "A credit of $30.64 is left from an earlier change."),
        (
            "credit_after_pro",
            "After cancelling, it stays on the account and pays for a new plan there.",
        ),
        (
            "back_on_pro",
            "The credit is used up with the payment on 8 March 2027. That one is $4.51,",
        ),
        ("credit", "a credit of $30.64 for the next payments"),
        ("credit", "  - A refund isn't possible, because nothing was paid for this invoice."),
        ("back_on_pro", "A refund of up to $1.93 is possible until 26 January 2027. More isn't"),
        ("back_on_pro", "isn't possible, because $15.49 of it became credit.\n"),
        ("back_on_pro", "A refund of up to $10.00 is possible until 22 January 2027.\n"),
        (
            "downgraded",
            "More isn't possible, because $30.64 of it became credit.",
        ),
        ("ended", "Pro ended on 18 December 2026, because it wasn't paid."),
        ("ended", "$10.00, never paid, and it won't be charged anymore"),
        ("refund_waiting", "A refund of $10.00 was asked for on 10 January 2027. A person still"),
        ("refund_waiting", "has to decide about it, and there's no fixed time for that."),
        ("refund_rejected", "A person rejected it on 11 January 2027. They didn't write why."),
        ("refund_refunded", "A person approved it on 11 January 2027, and the money went back"),
        ("refund_refunded", "are $10.00 in total, and $10.00 of it was given back."),
    ],
)
def test_the_facts_say_what_customers_ask_about(name: str, sentence: str) -> None:
    assert sentence in facts(ACCOUNTS[name])


@pytest.mark.parametrize(
    ("subscription", "sentence"),
    [
        (
            replace(TRIAL, cancel_at=TRIAL.trial_end),
            "The trial was cancelled, so nothing more is charged.",
        ),
        (
            replace(ACTIVE, status=Status.INCOMPLETE_EXPIRED),
            "The first payment for Pro failed, so that plan never started.",
        ),
        (
            replace(ACTIVE, status=Status.CANCELED, ended_at=on("2027-01-13")),
            "Pro ended on 13 January 2027, because it was cancelled.",
        ),
        (
            replace(ACTIVE, status=Status.PAST_DUE),
            "The last payment failed and is still open.",
        ),
    ],
)
def test_facts_about_a_canceled_or_unpaid_subscription(
    subscription: Subscription, sentence: str
) -> None:
    assert sentence in facts(account("2027-01-13", subscription, [], []))


def test_a_plan_without_access_is_free() -> None:
    told = facts(account("2027-01-13", replace(ACTIVE, status=Status.PAUSED), [], []))
    assert "The plan is Free. It costs nothing and has 3 projects.\nNothing was charged" in told


@pytest.mark.parametrize(
    ("state", "note", "sentence"),
    [
        (RefundState.REJECTED, "The plan was used.", "They wrote: The plan was used."),
        (RefundState.APPROVED, None, "The money isn't back yet, it's on its way to the card."),
    ],
)
def test_facts_about_a_decided_refund(state: RefundState, note: str | None, sentence: str) -> None:
    waiting = ACCOUNTS["refund_waiting"]
    decided = replace(waiting.refunds[0], state=state, note=note, decided_at=on("2027-01-11"))
    assert sentence in facts(replace(waiting, refunds=(decided,)))


@pytest.mark.parametrize(
    ("status", "sentence"),
    [
        (InvoiceStatus.VOID, "$10.00, cancelled and never charged"),
        (InvoiceStatus.UNCOLLECTIBLE, "$10.00, never paid"),
    ],
)
def test_facts_about_an_invoice_that_was_never_paid(status: InvoiceStatus, sentence: str) -> None:
    whole = paid("OAKTR9P2-0001", "2027-01-12", STARTED, PRO_MONTH)
    invoice = replace(whole, status=status, amount_paid=0, paid_at=None)
    assert sentence in facts(account("2027-01-13", ACTIVE, [invoice], []))


def test_a_change_with_unknown_lines_is_still_a_change() -> None:
    account = ACCOUNTS["upgraded"]
    change = replace(account.invoices[0], lines=(Line("Something new at Stripe", 1355),))
    told = facts(replace(account, invoices=(change, *account.invoices[1:])))
    assert "from 13 January 2027 for a change of the plan: $13.55 paid" in told


def test_the_sum_of_a_change_is_only_there_when_something_was_paid() -> None:
    assert "  - So it's " not in facts(ACCOUNTS["credit"])


@pytest.mark.parametrize(
    ("refunded", "sentence"),
    [
        (
            500,
            "$20.32 for the rest of the month at the new price, minus $1.77 that was already paid",
        ),
        (677, None),
    ],
)
def test_the_sum_leaves_out_what_was_refunded(refunded: int, sentence: str | None) -> None:
    account = ACCOUNTS["upgraded"]
    change = account.invoices[0]
    lines = (*change.lines, Line(ALREADY_REFUNDED, refunded))
    changed = replace(change, lines=lines, total=change.total + refunded)
    told = facts(replace(account, invoices=(changed, *account.invoices[1:])))
    assert f"  - Already refunded: ${refunded / 100:.2f}" in told
    assert f"  - So it's {sentence}" in told if sentence else "  - So it's " not in told


def test_the_payment_of_a_new_month_is_still_to_come() -> None:
    started = replace(ACTIVE, due_invoice=DueInvoice(1000, 400, on("2027-01-12")))
    told = facts(account("2027-01-12", started, [], []))
    assert (
        "It isn't cancelled.\n"
        "A new month started on 12 January 2027 and isn't paid yet.\n"
        "Its payment of $4.00 is charged within an hour.\n"
        "The payment after that is on 12 February 2027.\n"
        "If the customer cancels today, that payment of $4.00 still happens.\n"
        "Nothing is charged after that, and everything still works until 12 February 2027."
    ) in told
    assert "- Change the plan or the seats after the payment for the new month: the button" in told


def test_a_month_that_started_is_charged_after_a_cancellation_too() -> None:
    due = DueInvoice(1000, 1000, on("2027-01-12"))
    cancelled = replace(ACTIVE, cancel_at=ACTIVE.period_end, due_invoice=due)
    told = facts(account("2027-01-12", cancelled, [], []))
    assert (
        "Its payment of $10.00 is charged within an hour.\n"
        "The plan was cancelled, so nothing more is charged after that.\n"
    ) in told


def test_two_payments_that_look_the_same_are_for_a_person() -> None:
    account = ACCOUNTS["pro"]
    newest = account.invoices[0]
    again = replace(newest, id="in_again", number="OAKTR9P2-0005")
    twice = facts(replace(account, invoices=(again, *account.invoices)))
    assert "Two payments look the same, so a person should check them." in twice
    assert "nothing was paid twice" not in twice

    given_back = replace(again, refunded=again.amount_paid)
    with_credit = replace(again, amount_due=500, amount_paid=500)
    for other in (given_back, with_credit):
        told = facts(replace(account, invoices=(other, *account.invoices)))
        assert "nothing was paid twice" in told


def test_a_change_that_is_not_paid_leaves_the_plan_and_the_credit() -> None:
    account = ACCOUNTS["credit"]
    declined = replace(
        paid("OAKTR9P2-0003", "2027-01-12", CHANGED, Line("Remaining time", 5000)),
        status=InvoiceStatus.OPEN,
        amount_due=1936,
        amount_paid=0,
        paid_at=None,
    )
    told = facts(replace(account, invoices=(declined, *account.invoices)))
    assert "$19.36, not paid, so the plan didn't change" in told
    assert "A credit of $30.64 is left from an earlier change." in told


def test_a_credit_that_pays_for_more_than_a_year() -> None:
    account = ACCOUNTS["credit"]
    change, payment = account.invoices
    told = facts(replace(account, invoices=(replace(change, total=-15000), payment)))
    assert "The credit is used up with the payment on 8 April 2028. That one is $0.00," in told
    assert "The credit pays $120.00 of that, so $0.00 is charged." in told


def test_a_credit_that_is_smaller_than_the_next_payment() -> None:
    account = ACCOUNTS["credit"]
    change, payment = account.invoices
    told = facts(replace(account, invoices=(replace(change, total=-400), payment)))
    assert "With the credit of $4.00, the next payment on 8 February 2027 is $6.00." in told
    assert "After that payment, $0.00 of the credit is left." in told
    assert "used up" not in told


@pytest.mark.parametrize(
    ("credit", "seats", "next_payment", "last_payment"),
    [
        (950, None, "$0.50.", None),
        (951, None, "$0.00.", "12 March 2027. That one is $10.49,"),
        (1950, None, "$0.00.", "12 March 2027. That one is $0.50,"),
        (1997, None, "$0.00.", "12 April 2027. That one is $10.03,"),
        (2000, None, "$0.00.", "12 March 2027. That one is $0.00,"),
        (2996, 5, "$0.00.", "12 March 2027. That one is $30.04,"),
    ],
)
def test_less_than_fifty_cents_wait_for_the_payment_after_that(
    credit: int, seats: int | None, next_payment: str, last_payment: str | None
) -> None:
    now = plan(TEAM if seats else PRO, "2027-01-12", "2027-02-12", seats=seats or 1)
    change = paid("OAKTR9P2-0002", "2027-01-12", CHANGED, Line("Unused time", -credit))
    told = facts(account("2027-01-12", now, [change], []))
    assert f"the next payment on 12 February 2027 is {next_payment}" in told
    if last_payment:
        assert f"The credit is used up with the payment on {last_payment}" in told
    else:
        assert "used up" not in told


def test_cents_from_an_earlier_invoice_are_no_credit() -> None:
    before = paid("OAKTR9P2-0001", "2026-12-12", RENEWED, PRO_MONTH)
    before = replace(before, amount_due=0, amount_paid=0)
    invoice = paid("OAKTR9P2-0002", "2027-01-12", RENEWED, PRO_MONTH)
    invoice = replace(invoice, amount_due=1003, amount_paid=1003)
    told = facts(account("2027-01-13", ACTIVE, [invoice, before], []))
    assert "A refund of up to $10.00 is possible until 26 January 2027.\n" in told


def test_a_few_cents_that_were_never_charged_are_part_of_the_next_payment() -> None:
    account = ACCOUNTS["credit"]
    change, payment = account.invoices
    small = replace(change, total=12, amount_due=0, amount_paid=0)
    told = facts(replace(account, invoices=(small, payment)))
    assert (
        "The next payment of $10.12 is on 8 February 2027.\n"
        "$0.12 of it is still open from an earlier invoice.\n"
    ) in told
    assert "$0.12, nothing was charged" in told


@pytest.mark.parametrize(
    ("due", "left"),
    [(0, "A credit of $20.64 is left from an earlier change."), (1000, "A credit of $30.64 is")],
)
def test_the_payment_of_a_new_month_uses_the_credit_first(due: int, left: str) -> None:
    account = ACCOUNTS["credit"]
    started = replace(ACTIVE, due_invoice=DueInvoice(1000, due, on("2027-01-12")))
    told = facts(replace(account, customer=replace(account.customer, state=State(started))))
    assert f"Its payment of ${due / 100:.2f} is charged within an hour." in told
    assert left in told


def test_a_credit_also_pays_after_a_trial() -> None:
    account = ACCOUNTS["credit"]
    told = facts(replace(account, customer=replace(account.customer, state=State(TRIAL))))
    assert "The first payment of $0.00 is on 16 January 2027." in told
    assert "A credit of $30.64 is left from an earlier change." in told


def test_a_payment_that_is_all_credit_now() -> None:
    account = ACCOUNTS["downgraded"]
    change, payment = account.invoices
    whole = replace(change, total=-6000)
    told = facts(replace(account, invoices=(whole, payment)))
    assert "  - A refund isn't possible, because it became credit for the next payments." in told


def test_a_payment_that_used_a_credit() -> None:
    invoice = replace(
        paid("OAKTR9P2-0001", "2027-01-12", STARTED, PRO_MONTH), amount_due=400, amount_paid=400
    )
    told = facts(account("2027-01-13", ACTIVE, [invoice], []))
    assert "$4.00 paid on 12 January 2027, after a credit of $6.00" in told


@pytest.mark.parametrize(
    ("before", "after", "sentence"),
    [
        (
            plan(TEAM, "2027-01-12", "2027-02-12", seats=5),
            plan(TEAM, "2027-01-12", "2027-02-12", seats=15),
            "The seats changed from 5 to 15",
        ),
        (
            replace(ACTIVE, cancel_at=on("2027-02-12")),
            ACTIVE,
            "The cancellation was undone",
        ),
        (
            TRIAL,
            replace(TRIAL, status=Status.ACTIVE),
            "The trial ended and the first month started",
        ),
    ],
)
def test_facts_about_changes_of_a_subscription(
    before: Subscription, after: Subscription, sentence: str
) -> None:
    told = facts(account("2027-01-13", after, [], [changed("2027-01-13", before, after)]))
    assert f"- 13 January 2027: {sentence}" in told


def test_an_account_that_became_read_only() -> None:
    late = replace(ACTIVE, status=Status.PAST_DUE)
    entry = changed("2027-01-19", late, late)
    entry["before"]["access"]["read_only"] = False
    told = facts(account("2027-01-19", late, [], [entry]))
    assert "- 19 January 2027: The account became read only" in told


def test_steps_that_customers_do_not_know_are_left_out() -> None:
    entries = [sent("2027-01-12", "demo.time_travel"), changed("2027-01-12", None, None)]
    assert "Nothing happened yet." in facts(account("2027-01-13", None, [], entries))


def test_the_history_is_in_the_order_of_the_days() -> None:
    entries = [
        sent("2027-01-09", "email.trial_ending"),
        sent("2027-01-12", "email.payment_received"),
    ]
    told = facts(account("2027-01-13", ACTIVE, [], entries))
    assert told.index("- 12 January 2027") < told.index("- 9 January 2027")


def test_a_long_history_is_cut() -> None:
    invoices = [paid(f"OAKTR9P2-{n:04}", "2027-01-12", STARTED, PRO_MONTH) for n in range(30)]
    entries = [sent("2027-01-12", "email.payment_received")] * 30
    told = facts(account("2027-01-13", ACTIVE, invoices, entries))
    assert told.count("- Invoice OAKTR9P2-") == MAX_LISTED_INVOICES
    assert told.count("Evergreen sent a receipt") == MAX_LISTED_EVENTS
    assert "All payments so far are $300.00 in total." in told


def test_every_day_is_counted_from_the_time_of_the_account() -> None:
    before: Account = ACCOUNTS["pro"]
    later = replace(before, time=before.time + timedelta(days=6))
    assert "A refund of up to $10.00 is possible until 26 January 2027." in facts(before)
    assert "A refund was possible until 26 January 2027 and isn't anymore." in facts(later)
