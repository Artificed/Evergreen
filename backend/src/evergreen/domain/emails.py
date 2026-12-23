from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

from evergreen.domain.access import GRACE
from evergreen.domain.plans import FREE, Plan


class EmailKind(StrEnum):
    PAYMENT_FAILED = "payment_failed"
    PAYMENT_RECEIVED = "payment_received"
    PAYMENT_REMINDER = "payment_reminder"
    READ_ONLY = "read_only"
    SUBSCRIPTION_ENDED = "subscription_ended"
    TRIAL_ENDING = "trial_ending"


@dataclass(frozen=True, slots=True)
class Email:
    kind: EmailKind
    subject: str
    text: str


def dollars(cents: int) -> str:
    return f"${cents / 100:,.2f}"


def day(moment: datetime) -> str:
    in_utc = moment.astimezone(UTC)
    return f"{in_utc.day} {in_utc:%B %Y}"


def payment_failed(plan: Plan, cents: int, works_until: datetime) -> Email:
    return Email(
        EmailKind.PAYMENT_FAILED,
        "Your payment didn't go through",
        f"We couldn't charge your card {dollars(cents)} for Evergreen {plan.name}.\n\n"
        f"Everything keeps working until {day(works_until)}. Choose a card that works on the "
        "billing page before then and we'll charge it right away.",
    )


def payment_reminder(plan: Plan, cents: int, works_until: datetime) -> Email:
    return Email(
        EmailKind.PAYMENT_REMINDER,
        "Your payment is still open",
        f"We still couldn't charge your card {dollars(cents)} for Evergreen {plan.name}.\n\n"
        f"Your account only keeps working until {day(works_until)}. Choose a card that works on "
        "the billing page before then and nothing changes for you.",
    )


def read_only(plan: Plan, cents: int) -> Email:
    return Email(
        EmailKind.READ_ONLY,
        "Your account is read only now",
        f"We tried for {GRACE.days} days and couldn't charge your card {dollars(cents)} for "
        f"Evergreen {plan.name}. You can still see everything, but you can't change anything.\n\n"
        "Choose a card that works on the billing page. We'll charge it right away and everything "
        "works again.",
    )


def payment_received(cents: int, number: str) -> Email:
    return Email(
        EmailKind.PAYMENT_RECEIVED,
        "Thanks for your payment",
        f"We got your payment of {dollars(cents)}. You can find invoice {number} on the billing "
        "page.",
    )


def trial_ending(plan: Plan, monthly_cents: int, ends_at: datetime) -> Email:
    return Email(
        EmailKind.TRIAL_ENDING,
        f"Your trial ends on {day(ends_at)}",
        f"Your free trial of Evergreen {plan.name} ends on {day(ends_at)}. After that it costs "
        f"{dollars(monthly_cents)} a month.\n\n"
        "If you don't want to keep it, cancel before then on the billing page and you won't pay "
        "anything.",
    )


def subscription_ended(plan: Plan, ended_at: datetime, *, unpaid: bool) -> Email:
    start = "We couldn't charge your card, so your" if unpaid else "Your"
    return Email(
        EmailKind.SUBSCRIPTION_ENDED,
        "Your subscription ended",
        f"{start} subscription to Evergreen {plan.name} ended on {day(ended_at)}. You're on the "
        f"{FREE.name} plan now.\n\n"
        f"All your projects are still there. You can keep working on the {FREE.projects} oldest "
        "ones and look at the others.",
    )
