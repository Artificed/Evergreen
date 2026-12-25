from dataclasses import replace
from datetime import UTC, datetime

from evergreen.domain.access import decide
from evergreen.domain.accounts import Account
from evergreen.domain.customers import Customer, State
from evergreen.domain.invoices import DueInvoice, Invoice, InvoiceStatus, LateInvoice, Line
from evergreen.domain.plans import PRO, TEAM, Plan
from evergreen.domain.records import Record, access_record, subscription_record
from evergreen.domain.refunds import Refund, RefundState
from evergreen.domain.subscriptions import Status, Subscription

STARTED, RENEWED, CHANGED = "subscription_create", "subscription_cycle", "subscription_update"
FREE_TRIAL = Line("Free trial for 1 × Pro", 0)
PRO_MONTH = Line("1 × Pro (at $10.00 / month)", 1000)


def on(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(hour=9, tzinfo=UTC)


def team_month(seats: int, cents: int) -> Line:
    return Line(f"{seats} × Team (at $30.00 per 5 units / month)", cents)


def paid(number: str, date: str, reason: str, *lines: Line) -> Invoice:
    total = sum(line.amount for line in lines)
    return Invoice(
        id=f"in_{number}",
        number=number,
        subscription_id="sub_1",
        status=InvoiceStatus.PAID,
        unpaid=False,
        finalized_at=on(date),
        reason=reason,
        currency="usd",
        total=total,
        amount_due=max(total, 0),
        amount_paid=max(total, 0),
        paid_at=on(date),
        lines=lines,
    )


def unpaid(number: str, date: str, reason: str, *lines: Line) -> Invoice:
    whole = paid(number, date, reason, *lines)
    return replace(whole, status=InvoiceStatus.OPEN, unpaid=True, amount_paid=0, paid_at=None)


def plan(kind: Plan, start: str, end: str, seats: int = 1) -> Subscription:
    return Subscription(
        id="sub_1",
        status=Status.ACTIVE,
        plan=kind,
        seats=seats,
        created=on(start),
        period_start=on(start),
        period_end=on(end),
    )


def state(subscription: Subscription | None, date: str) -> Record:
    return {
        "subscription": subscription and subscription_record(subscription),
        "access": access_record(decide(subscription, frozenset(), on(date))),
    }


def changed(date: str, before: Subscription | None, after: Subscription | None) -> Record:
    return {
        "at": on(date).isoformat(),
        "event": {"source": "stripe", "type": "customer.subscription.updated"},
        "before": state(before, date),
        "after": state(after, date),
    }


def sent(date: str, kind: str) -> Record:
    return {"at": on(date).isoformat(), "event": {"source": "evergreen", "type": kind}}


def account(
    today: str,
    subscription: Subscription | None,
    invoices: list[Invoice],
    entries: list[Record],
    *refunds: Refund,
) -> Account:
    customer = Customer("demo-41", "cus_1", state=State(subscription))
    return Account(customer, on(today), tuple(invoices), tuple(entries), refunds)


def refund(number: str, date: str, state: RefundState) -> Refund:
    asked = Refund(f"in_{number}", number, 1000, "usd", on(date), "question-0")
    if state is RefundState.WAITING:
        return asked
    return replace(asked, state=state, decided_at=on("2027-01-11"))


TRIAL = replace(
    plan(PRO, "2027-01-09", "2027-01-16"),
    status=Status.TRIALING,
    trial_end=on("2027-01-16"),
)
PRO_TRIED = replace(
    plan(PRO, "2027-01-01", "2027-01-08"),
    status=Status.TRIALING,
    trial_end=on("2027-01-08"),
)
PRO_STARTED = plan(PRO, "2027-01-08", "2027-02-08")
PRO_NOT_PAID_YET = replace(PRO_STARTED, due_invoice=DueInvoice(1000, 1000, on("2027-01-08")))
PRO_BEFORE = plan(PRO, "2027-01-03", "2027-02-03")
TEAM_AFTER = plan(TEAM, "2027-01-03", "2027-02-03", seats=5)
PRO_KEPT = plan(PRO, "2026-12-28", "2027-01-28")
PRO_CANCELLED = replace(PRO_KEPT, cancel_at=on("2027-01-28"))
TEAM_PAID = plan(TEAM, "2026-12-10", "2027-01-10", seats=10)
TEAM_LATE = replace(
    plan(TEAM, "2027-01-10", "2027-02-10", seats=10),
    status=Status.PAST_DUE,
    late_invoice=LateInvoice("in_CEDAR5TW-0003", on("2027-01-10")),
)
PRO_PAID = plan(PRO, "2026-12-02", "2027-01-02")
PRO_LATE = replace(
    plan(PRO, "2027-01-02", "2027-02-02"),
    status=Status.PAST_DUE,
    late_invoice=LateInvoice("in_ASPEN3QM-0003", on("2027-01-02")),
)
TEAM_TRIED = plan(TEAM, "2027-01-08", "2027-02-08", seats=5)
TEAM_BEFORE = plan(TEAM, "2027-01-08", "2027-02-08", seats=10)
PRO_WITH_CREDIT = plan(PRO, "2027-01-08", "2027-02-08")
PRO_AFTER_CREDIT = replace(
    PRO_WITH_CREDIT,
    status=Status.CANCELED,
    ended_at=on("2027-02-08"),
    cancel_reason="cancellation_requested",
)
PRO_UNPAID = replace(
    plan(PRO, "2026-12-04", "2027-01-04"),
    status=Status.PAST_DUE,
    late_invoice=LateInvoice("in_WILLOW8F-0003", on("2026-12-04")),
)
PRO_ENDED = replace(
    PRO_UNPAID,
    status=Status.CANCELED,
    ended_at=on("2026-12-18"),
    cancel_reason="payment_failed",
)
PRO_JANUARY = plan(PRO, "2027-01-06", "2027-02-06")

ACCOUNTS = {
    "new": account("2027-01-12", None, [], []),
    "trial": account(
        "2027-01-12",
        TRIAL,
        [paid("MAPLE7QX-0001", "2027-01-09", STARTED, FREE_TRIAL)],
        [changed("2027-01-09", None, TRIAL)],
    ),
    "new_month": account(
        "2027-01-08",
        PRO_NOT_PAID_YET,
        [paid("ROWAN2YB-0001", "2027-01-01", STARTED, FREE_TRIAL)],
        [
            changed("2027-01-08", PRO_TRIED, PRO_NOT_PAID_YET),
            sent("2027-01-05", "email.trial_ending"),
            changed("2027-01-01", None, PRO_TRIED),
        ],
    ),
    "first_month": account(
        "2027-01-12",
        PRO_STARTED,
        [
            paid("ROWAN2YB-0002", "2027-01-08", RENEWED, PRO_MONTH),
            paid("ROWAN2YB-0001", "2027-01-01", STARTED, FREE_TRIAL),
        ],
        [
            changed("2027-01-08", PRO_TRIED, PRO_STARTED),
            sent("2027-01-08", "email.payment_received"),
            sent("2027-01-05", "email.trial_ending"),
            changed("2027-01-01", None, PRO_TRIED),
        ],
    ),
    "declined": account(
        "2027-01-12",
        PRO_STARTED,
        [
            unpaid(
                "ALDER3PW-0003",
                "2027-01-12",
                CHANGED,
                Line("Unused time on Pro after 12 Jan 2027", -871),
                Line("Remaining time on 5 × Team after 12 Jan 2027", 2613),
            ),
            paid("ALDER3PW-0002", "2027-01-08", RENEWED, PRO_MONTH),
            paid("ALDER3PW-0001", "2027-01-01", STARTED, FREE_TRIAL),
        ],
        [
            changed("2027-01-08", PRO_TRIED, PRO_STARTED),
            sent("2027-01-08", "email.payment_received"),
            sent("2027-01-05", "email.trial_ending"),
            changed("2027-01-01", None, PRO_TRIED),
        ],
    ),
    "pro": account(
        "2027-01-20",
        plan(PRO, "2027-01-12", "2027-02-12"),
        [
            paid("OAKTR9P2-0004", "2027-01-12", RENEWED, PRO_MONTH),
            paid("OAKTR9P2-0003", "2026-12-12", RENEWED, PRO_MONTH),
            paid("OAKTR9P2-0002", "2026-11-12", RENEWED, PRO_MONTH),
            paid("OAKTR9P2-0001", "2026-11-05", STARTED, FREE_TRIAL),
        ],
        [
            sent("2027-01-12", "email.payment_received"),
            sent("2026-12-12", "email.payment_received"),
            sent("2026-11-12", "email.payment_received"),
            sent("2026-11-09", "email.trial_ending"),
            changed("2026-11-05", None, plan(PRO, "2026-11-05", "2026-11-12")),
        ],
    ),
    "upgraded": account(
        "2027-01-14",
        TEAM_AFTER,
        [
            paid(
                "BIRCH2KD-0003",
                "2027-01-13",
                CHANGED,
                Line("Unused time on Pro after 13 Jan 2027", -677),
                Line("Remaining time on 5 × Team after 13 Jan 2027", 2032),
            ),
            paid("BIRCH2KD-0002", "2027-01-03", RENEWED, PRO_MONTH),
            paid("BIRCH2KD-0001", "2026-12-27", STARTED, FREE_TRIAL),
        ],
        [
            sent("2027-01-13", "email.payment_received"),
            changed("2027-01-13", PRO_BEFORE, TEAM_AFTER),
            sent("2027-01-03", "email.payment_received"),
            changed("2026-12-27", None, PRO_BEFORE),
        ],
    ),
    "back_on_pro": account(
        "2027-01-18",
        PRO_STARTED,
        [
            paid(
                "LARCH4VD-0004",
                "2027-01-15",
                CHANGED,
                Line("Unused time on 5 × Team after 15 Jan 2027", -2323),
                Line("Remaining time on Pro after 15 Jan 2027", 774),
            ),
            paid(
                "LARCH4VD-0003",
                "2027-01-12",
                CHANGED,
                Line("Unused time on Pro after 12 Jan 2027", -871),
                Line("Remaining time on 5 × Team after 12 Jan 2027", 2613),
            ),
            paid("LARCH4VD-0002", "2027-01-08", RENEWED, PRO_MONTH),
            paid("LARCH4VD-0001", "2027-01-01", STARTED, FREE_TRIAL),
        ],
        [
            changed("2027-01-15", TEAM_TRIED, PRO_STARTED),
            sent("2027-01-12", "email.payment_received"),
            changed("2027-01-12", PRO_STARTED, TEAM_TRIED),
            sent("2027-01-08", "email.payment_received"),
            changed("2027-01-08", PRO_TRIED, PRO_STARTED),
            changed("2027-01-01", None, PRO_TRIED),
        ],
    ),
    "up_and_down": account(
        "2027-01-08",
        PRO_STARTED,
        [
            paid(
                "MAPLE7QX-0004",
                "2027-01-08",
                CHANGED,
                Line("Unused time on 5 × Team after 08 Jan 2027", -2996),
                Line("Remaining time on Pro after 08 Jan 2027", 999),
            ),
            paid(
                "MAPLE7QX-0003",
                "2027-01-08",
                CHANGED,
                Line("Unused time on Pro after 08 Jan 2027", -999),
                Line("Remaining time on 5 × Team after 08 Jan 2027", 2996),
            ),
            paid("MAPLE7QX-0002", "2027-01-08", RENEWED, PRO_MONTH),
            paid("MAPLE7QX-0001", "2027-01-01", STARTED, FREE_TRIAL),
        ],
        [
            changed("2027-01-08", TEAM_TRIED, PRO_STARTED),
            sent("2027-01-08", "email.payment_received"),
            changed("2027-01-08", PRO_STARTED, TEAM_TRIED),
            sent("2027-01-08", "email.payment_received"),
            changed("2027-01-08", PRO_TRIED, PRO_STARTED),
            changed("2027-01-01", None, PRO_TRIED),
        ],
    ),
    "cancelled": account(
        "2027-01-15",
        PRO_CANCELLED,
        [
            paid("LINDEN4H-0002", "2026-12-28", RENEWED, PRO_MONTH),
            paid("LINDEN4H-0001", "2026-12-21", STARTED, FREE_TRIAL),
        ],
        [
            changed("2027-01-14", PRO_KEPT, PRO_CANCELLED),
            sent("2026-12-28", "email.payment_received"),
            changed("2026-12-21", None, PRO_KEPT),
        ],
    ),
    "late": account(
        "2027-01-13",
        TEAM_LATE,
        [
            unpaid("CEDAR5TW-0003", "2027-01-10", RENEWED, team_month(10, 6000)),
            paid("CEDAR5TW-0002", "2026-12-10", RENEWED, team_month(10, 6000)),
            paid("CEDAR5TW-0001", "2026-11-10", STARTED, team_month(10, 6000)),
        ],
        [
            sent("2027-01-13", "late_payment.reminder"),
            sent("2027-01-10", "late_payment.first_email"),
            changed("2027-01-10", TEAM_PAID, TEAM_LATE),
            sent("2026-12-10", "email.payment_received"),
            changed("2026-11-10", None, TEAM_PAID),
        ],
    ),
    "read_only": account(
        "2027-01-11",
        PRO_LATE,
        [
            unpaid("ASPEN3QM-0003", "2027-01-02", RENEWED, PRO_MONTH),
            paid("ASPEN3QM-0002", "2026-12-02", RENEWED, PRO_MONTH),
            paid("ASPEN3QM-0001", "2026-11-25", STARTED, FREE_TRIAL),
        ],
        [
            sent("2027-01-09", "late_payment.read_only"),
            sent("2027-01-05", "late_payment.reminder"),
            sent("2027-01-02", "late_payment.first_email"),
            changed("2027-01-02", PRO_PAID, PRO_LATE),
            changed("2026-11-25", None, PRO_PAID),
        ],
    ),
    "credit": account(
        "2027-01-22",
        PRO_WITH_CREDIT,
        [
            paid(
                "HAZEL6RB-0002",
                "2027-01-20",
                CHANGED,
                Line("Unused time on 10 × Team after 20 Jan 2027", -3677),
                Line("Remaining time on Pro after 20 Jan 2027", 613),
            ),
            paid("HAZEL6RB-0001", "2027-01-08", STARTED, team_month(10, 6000)),
        ],
        [
            changed("2027-01-20", TEAM_BEFORE, PRO_WITH_CREDIT),
            sent("2027-01-08", "email.payment_received"),
            changed("2027-01-08", None, TEAM_BEFORE),
        ],
    ),
    "ended": account(
        "2027-01-05",
        PRO_ENDED,
        [
            unpaid("WILLOW8F-0003", "2026-12-04", RENEWED, PRO_MONTH),
            paid("WILLOW8F-0002", "2026-11-04", RENEWED, PRO_MONTH),
            paid("WILLOW8F-0001", "2026-10-28", STARTED, FREE_TRIAL),
        ],
        [
            sent("2026-12-18", "email.subscription_ended"),
            changed("2026-12-18", PRO_UNPAID, PRO_ENDED),
            sent("2026-12-11", "late_payment.read_only"),
            sent("2026-12-07", "late_payment.reminder"),
            sent("2026-12-04", "late_payment.first_email"),
            changed("2026-12-04", plan(PRO, "2026-11-04", "2026-12-04"), PRO_UNPAID),
        ],
    ),
    **{
        f"refund_{which}": account(
            "2027-01-12",
            PRO_JANUARY,
            [
                replace(
                    paid("POPLAR9V-0002", "2027-01-06", RENEWED, PRO_MONTH),
                    refunded=1000 if which is RefundState.REFUNDED else 0,
                ),
                paid("POPLAR9V-0001", "2026-12-30", STARTED, FREE_TRIAL),
            ],
            [
                sent("2027-01-10", "refund.requested"),
                sent("2027-01-06", "email.payment_received"),
                changed("2026-12-30", None, PRO_JANUARY),
            ],
            refund("POPLAR9V-0002", "2027-01-10", which),
        )
        for which in RefundState
    },
}
ACCOUNTS["downgraded"] = replace(ACCOUNTS["credit"], time=on("2027-01-21"))
ACCOUNTS["credit_after_pro"] = replace(
    ACCOUNTS["credit"],
    customer=Customer("demo-41", "cus_1", state=State(PRO_AFTER_CREDIT)),
    time=on("2027-02-15"),
    entries=(changed("2027-02-08", PRO_WITH_CREDIT, PRO_AFTER_CREDIT), *ACCOUNTS["credit"].entries),
)
ACCOUNTS["refund_same_day"] = replace(
    ACCOUNTS["refund_approved"],
    time=on("2027-01-06"),
    entries=(
        sent("2027-01-06", "refund.approved"),
        sent("2027-01-06", "refund.requested"),
        sent("2027-01-06", "email.payment_received"),
        *ACCOUNTS["refund_approved"].entries[-1:],
    ),
    refunds=tuple(
        replace(each, asked_at=on("2027-01-06"), decided_at=on("2027-01-06"))
        for each in ACCOUNTS["refund_approved"].refunds
    ),
)
