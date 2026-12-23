from dataclasses import replace
from datetime import timedelta

import pytest

from accounts import ACCOUNTS, PRO_MONTH, STARTED, TRIAL, account, changed, on, paid, plan, sent
from evergreen.domain.facts import MOST_EVENTS, MOST_INVOICES, Account, facts
from evergreen.domain.invoices import InvoiceStatus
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
        ("upgraded", "  - Unused time on Pro after 13 Jan 2027: -$6.77"),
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
        ("credit", "With that credit, the next payment on 8 February 2027 is $0.00."),
        ("credit", "After that payment, $20.64 of the credit is left."),
        ("credit", "a credit of $30.64 for the next payments"),
        ("credit", "  - A refund isn't possible, because nothing was paid for this invoice."),
        ("back_on_pro", "A refund of up to $11.93 is possible until 26 January 2027. More isn't"),
        ("back_on_pro", "because the credit of $15.49 stays for the next payments.\n"),
        ("back_on_pro", "A refund of up to $10.00 is possible until 22 January 2027.\n"),
        (
            "downgraded",
            "More isn't possible, because the credit of $30.64 stays for the next payments.",
        ),
        ("ended", "Pro ended on 18 December 2026, because it wasn't paid."),
        ("ended", "$10.00, never paid, and it won't be charged anymore"),
        ("refund_waiting", "A refund of $10.00 was asked for on 10 January 2027. A person still"),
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
def test_other_plans(subscription: Subscription, sentence: str) -> None:
    assert sentence in facts(account("2027-01-13", subscription, [], []))


def test_a_plan_without_access_is_free() -> None:
    told = facts(account("2027-01-13", replace(ACTIVE, status=Status.PAUSED), [], []))
    assert "The plan is Free. It costs nothing and has 3 projects.\nNothing was charged" in told


@pytest.mark.parametrize(
    ("state", "note", "sentence"),
    [
        (RefundState.REJECTED, "The plan was used.", "They wrote: The plan was used."),
        (RefundState.APPROVED, None, "and the money is on its way to the card."),
    ],
)
def test_other_decisions(state: RefundState, note: str | None, sentence: str) -> None:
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
def test_other_invoices(status: InvoiceStatus, sentence: str) -> None:
    whole = paid("OAKTR9P2-0001", "2027-01-12", STARTED, PRO_MONTH)
    invoice = replace(whole, status=status, amount_paid=0, paid_at=None)
    assert sentence in facts(account("2027-01-13", ACTIVE, [invoice], []))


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
            "The trial ended and the first month was paid",
        ),
    ],
)
def test_other_changes(before: Subscription, after: Subscription, sentence: str) -> None:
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
    assert told.count("- Invoice OAKTR9P2-") == MOST_INVOICES
    assert told.count("Evergreen sent a receipt") == MOST_EVENTS
    assert "All payments so far are $300.00 in total." in told


def test_every_day_is_counted_from_the_time_of_the_account() -> None:
    before: Account = ACCOUNTS["pro"]
    later = replace(before, time=before.time + timedelta(days=6))
    assert "A refund of up to $10.00 is possible until 26 January 2027." in facts(before)
    assert "A refund was possible until 26 January 2027 and isn't anymore." in facts(later)
