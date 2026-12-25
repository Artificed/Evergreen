import re
from collections.abc import Iterable, Iterator
from datetime import datetime
from math import ceil
from operator import itemgetter

from evergreen.domain.access import Banner, grace_ends
from evergreen.domain.accounts import Account
from evergreen.domain.emails import day, dollars
from evergreen.domain.invoices import PLAN_CHANGE, DueInvoice, Invoice, InvoiceStatus, charged
from evergreen.domain.plan_changes import ALREADY_REFUNDED, Choice, next_payment
from evergreen.domain.plans import FREE, PLANS, Plan
from evergreen.domain.records import Record, to_moment
from evergreen.domain.refunds import Refund, RefundState, refund_ends, still_paid
from evergreen.domain.subscriptions import Status, Subscription

ASK_A_PERSON = "Ask a person"
FIX_CARD = "Fix your card"
MAX_LISTED_INVOICES = 12
MAX_LISTED_EVENTS = 12
NEVER_STARTED = frozenset({Status.INCOMPLETE, Status.INCOMPLETE_EXPIRED})

REASONS = {
    "subscription_create": "the start of the plan",
    "subscription_cycle": "a new month of the plan",
    PLAN_CHANGE: "a change of the plan",
}
CHANGED_LINE = re.compile(
    r"^(?P<part>Unused|Remaining) time on (?:(?P<seats>\d+) \u00d7 )?(?P<plan>\w+) after "
)
OWN_STEPS = {
    "email.payment_received": "Evergreen sent a receipt",
    "email.subscription_ended": "Evergreen sent an email about the end of the plan",
    "email.trial_ending": "Evergreen sent an email about the end of the trial",
    "late_payment.first_email": "Evergreen sent an email about the failed payment",
    "late_payment.reminder": "Evergreen sent a reminder about the open payment",
    "late_payment.read_only": "Evergreen sent an email that the account is read only",
    "refund.requested": "The customer asked for a refund",
    "refund.approved": "A person approved the refund",
    "refund.rejected": "A person rejected the refund",
}
STATUS_CHANGES = {
    (Status.TRIALING, Status.ACTIVE): "The trial ended and the first month started",
    (Status.TRIALING, Status.PAST_DUE): "The trial ended and the first payment failed",
    (Status.ACTIVE, Status.PAST_DUE): "A payment failed",
    (Status.PAST_DUE, Status.ACTIVE): "The open payment arrived",
}


def signed(cents: int) -> str:
    return f"-{dollars(-cents)}" if cents < 0 else dollars(cents)


def named(plan: Plan, seats: int) -> str:
    return f"{plan.name} with {seats} {'seat' if seats == 1 else 'seats'}"


def free_facts(subscription: Subscription | None) -> Iterator[str]:
    yield f"The plan is {FREE.name}. It costs nothing and has {FREE.projects} projects."
    if subscription is None:
        yield "There was never a paid plan."
    elif subscription.status in NEVER_STARTED:
        yield f"The first payment for {subscription.plan.name} failed, so that plan never started."
    elif subscription.ended_at:
        unpaid = subscription.cancel_reason == "payment_failed"
        reason = "it wasn't paid" if unpaid else "it was cancelled"
        yield f"{subscription.plan.name} ended on {day(subscription.ended_at)}, because {reason}."


def due_payment_facts(subscription: Subscription) -> Iterator[str]:
    if due := subscription.due_invoice:
        started = day(subscription.period_start)
        yield f"A new month started on {started} and isn't paid yet."
        yield f"Its payment of {dollars(due.amount_due)} is charged within an hour."


def later_payment_facts(subscription: Subscription, due: DueInvoice) -> Iterator[str]:
    ends = day(subscription.period_end)
    yield f"The payment after that is on {ends}."
    yield f"If the customer cancels today, that payment of {dollars(due.amount_due)} still happens."
    yield f"Nothing is charged after that, and everything still works until {ends}."


def next_payment_facts(account: Account, subscription: Subscription) -> Iterator[str]:
    monthly = Choice(subscription.plan, subscription.seats).monthly_cents
    ends, credit = day(subscription.period_end), account.credit
    due, left = next_payment(subscription, credit), max(credit - monthly, 0)
    trial = subscription.status is Status.TRIALING
    if trial:
        yield f"It's in the free trial until {ends}, so nothing was paid for it yet."
        yield f"The first payment of {dollars(due)} is on {ends}."
    elif credit > 0:
        yield f"It's paid until {ends}."
        yield f"With the credit of {dollars(credit)}, the next payment on {ends} is {dollars(due)}."
        yield f"After that payment, {dollars(left)} of the credit is left."
        yield from end_of_credit_facts(credit, monthly, subscription)
    else:
        yield f"It's paid until {ends}. The next payment of {dollars(due)} is on {ends}."
        if credit < 0:
            yield f"{dollars(-credit)} of it is still open from an earlier invoice."
    yield from year_facts(credit, 12 * monthly)
    yield f"If the customer cancels today, nothing {'' if trial else 'more '}is charged."
    yield f"Everything still works until {ends} then, and after that the account is on {FREE.name}."


def end_of_credit_facts(credit: int, monthly: int, subscription: Subscription) -> Iterator[str]:
    payments = ceil(credit / monthly)
    rest = payments * monthly - credit
    if rest and not charged(rest):
        payments, rest = payments + 1, rest + monthly
    if payments > 1:
        last = day(subscription.renewal(payments - 1))
        price = dollars(rest)
        yield (
            f"The credit is used up with the payment on {last}. "
            f"That one is {price}, and every payment before it is $0.00."
        )


def year_facts(credit: int, year: int) -> Iterator[str]:
    yield f"If nothing changes, 12 months cost {dollars(year)}."
    if credit > 0:
        covered = min(credit, year)
        rest = dollars(year - covered)
        yield f"The credit pays {dollars(covered)} of that, so {rest} is charged."


def credit_facts(account: Account) -> Iterator[str]:
    if account.credit > 0:
        yield (
            f"A credit of {dollars(account.credit)} is left from an earlier change. "
            "It's never paid out."
        )
        yield "After cancelling, it stays on the account and pays for a new plan there."


def late_payment_facts(account: Account, subscription: Subscription) -> Iterator[str]:
    invoice, ends = account.late_invoice(), day(grace_ends(subscription))
    yield (
        f"The payment of {dollars(invoice.amount_due)} for invoice {invoice.number} failed on "
        f"{day(invoice.finalized_at)} and is still open."
        if invoice
        else "The last payment failed and is still open."
    )
    if account.access.banner is Banner.READ_ONLY:
        yield f"The account is read only since {ends}, so nothing on it can be changed."
        yield "All projects are still there to look at, but none of them can be worked on."
        yield "That's over as soon as the payment arrives."
    else:
        yield f"Everything works until {ends}. After that the account is read only until it's paid."
    yield f"If it's never paid, the plan ends and the account moves to {FREE.name}."


def plan_facts(account: Account) -> Iterator[str]:
    subscription, access = account.subscription, account.access
    if subscription is None or access.plan is FREE:
        yield from free_facts(subscription)
        return
    choice = Choice(subscription.plan, subscription.seats)
    price = dollars(choice.monthly_cents)
    yield f"The plan is {named(choice.plan, choice.seats)} for {price} a month."
    if access.banner:
        yield from late_payment_facts(account, subscription)
    elif subscription.cancel_at:
        what = "trial" if subscription.status is Status.TRIALING else "plan"
        ends = day(subscription.cancel_at)
        yield from due_payment_facts(subscription)
        after = " after that" if subscription.due_invoice else ""
        yield f"The {what} was cancelled, so nothing more is charged{after}."
        yield f"Everything still works until {ends}. After that the account moves to {FREE.name}."
    else:
        yield "It isn't cancelled."
        if due := subscription.due_invoice:
            yield from due_payment_facts(subscription)
            yield from later_payment_facts(subscription, due)
        else:
            yield from next_payment_facts(account, subscription)


def describe_decision(refund: Refund) -> str:
    when = f" on {day(refund.decided_at)}" if refund.decided_at else ""
    if refund.state is RefundState.WAITING:
        return "A person still has to decide about it, and there's no fixed time for that."
    if refund.state is RefundState.REJECTED:
        why = f"They wrote: {refund.note}" if refund.note else "They didn't write why."
        return f"A person rejected it{when}. {why}"
    if refund.state is RefundState.APPROVED:
        return f"A person approved it{when}. The money isn't back yet, it's on its way to the card."
    return f"A person approved it{when}, and the money went back to the card."


def describe_credit(account: Account, invoice: Invoice) -> str:
    paid = min(still_paid(invoice), invoice.total - invoice.refunded)
    credit = paid - account.refundable(invoice)
    return f" More isn't possible, because {dollars(credit)} of it became credit." if credit else ""


def describe_refund(account: Account, invoice: Invoice) -> str | None:
    if refund := account.refund(invoice):
        asked = f"A refund of {dollars(refund.amount)} was asked for on {day(refund.asked_at)}."
        return f"{asked} {describe_decision(refund)}"
    if invoice.total < 0:
        return "A refund isn't possible, because nothing was paid for this invoice."
    ends = refund_ends(invoice)
    if ends is None:
        return None
    if account.time >= ends:
        return f"A refund was possible until {day(ends)} and isn't anymore."
    refundable = account.refundable(invoice)
    if not refundable:
        return "A refund isn't possible, because it became credit for the next payments."
    credit = describe_credit(account, invoice)
    return f"A refund of up to {dollars(refundable)} is possible until {day(ends)}.{credit}"


def describe_open_payment(account: Account, invoice: Invoice) -> str:
    if invoice.is_declined_change:
        return "not paid, so the plan didn't change"
    ended = account.access.plan is FREE
    return "never paid, and it won't be charged anymore" if ended else "not paid yet"


def describe_payment(account: Account, invoice: Invoice) -> str:
    if invoice.status is InvoiceStatus.OPEN:
        return f"{dollars(invoice.amount_due)}, {describe_open_payment(account, invoice)}"
    if invoice.status is InvoiceStatus.VOID:
        return f"{dollars(invoice.total)}, cancelled and never charged"
    if invoice.status is InvoiceStatus.UNCOLLECTIBLE:
        return f"{dollars(invoice.amount_due)}, never paid"
    if invoice.total < 0:
        return f"a credit of {dollars(-invoice.total)} for the next payments"
    if not invoice.amount_paid:
        return f"{dollars(invoice.total)}, nothing was charged"
    when = f" on {day(invoice.paid_at)}" if invoice.paid_at else ""
    credit = invoice.total - invoice.amount_paid
    rest = f", after a credit of {dollars(credit)}" if credit > 0 else ""
    return f"{dollars(invoice.amount_paid)} paid{when}{rest}"


def look_the_same(paid: Iterable[Invoice]) -> bool:
    kept = [
        (day(invoice.finalized_at), invoice.amount_paid, invoice.lines)
        for invoice in paid
        if still_paid(invoice)
    ]
    return len(set(kept)) < len(kept)


def payment_facts(account: Account) -> Iterator[str]:
    paid = [invoice for invoice in account.invoices if invoice.amount_paid]
    if not paid:
        yield "Nothing was charged so far."
        return
    latest, returned = paid[0], sum(invoice.refunded for invoice in paid)
    when = day(latest.paid_at or latest.finalized_at)
    amount = dollars(latest.amount_paid)
    yield f"The last payment was {amount} on {when}, for invoice {latest.number}."
    total = dollars(sum(invoice.amount_paid for invoice in paid))
    back = f", and {dollars(returned)} of it was given back" if returned else ""
    yield f"All payments so far are {total} in total{back}."
    if look_the_same(paid):
        yield "Two payments look the same, so a person should check them."
    elif len(paid) > 1:
        yield "Every payment has its own invoice for its own reason, so nothing was paid twice."


def button_facts(account: Account) -> Iterator[str]:
    subscription, access = account.subscription, account.access
    name = access.plan.name
    if access.plan is FREE or subscription is None:
        yield '- Start a paid plan: pick one under "Pick a plan" on the account page.'
    elif access.banner:
        yield f'- Pay, also with another card: the button "{FIX_CARD}" on the account page.'
        yield f'- Change or cancel {name}: press "{FIX_CARD}" first.'
    elif subscription.cancel_at:
        yield f'- Stay on {name}: the button "Keep {name}" on the account page.'
        yield f'- Change to another plan: press "Keep {name}" first.'
    else:
        when = " after the payment for the new month" if subscription.due_invoice else ""
        yield f'- Change the plan or the seats{when}: the button "Change plan" on the account page.'
        yield f'- Cancel {name}: the button "Change plan", then "Cancel {name}".'
        yield '- Use another card: the button "Change plan", then "Update your card".'
    if account.invoices:
        yield '- See or download an invoice: the list "Invoices" on the account page.'
    yield f'- Ask a person at Evergreen: the button "{ASK_A_PERSON}" under this answer.'


def describe_reason(invoice: Invoice) -> str:
    plans = {}
    for line in invoice.lines:
        if found := CHANGED_LINE.match(line.description):
            seats = f" with {found['seats']} seats" if found["seats"] else ""
            plans[found["part"]] = f"{found['plan']}{seats}"
    if plans.keys() == {"Unused", "Remaining"}:
        return f"the change from {plans['Unused']} to {plans['Remaining']}"
    return REASONS.get(invoice.reason, "something else")


def sum_facts(invoice: Invoice) -> Iterator[str]:
    refunded = sum(line.amount for line in invoice.lines if line.description == ALREADY_REFUNDED)
    price = sum(max(line.amount, 0) for line in invoice.lines) - refunded
    before = price - invoice.total
    if invoice.reason == PLAN_CHANGE and invoice.total > 0 and before:
        yield (
            f"  - So it's {dollars(price)} for the rest of the month at the new price, "
            f"minus {dollars(before)} that was already paid for it."
        )


def invoice_facts(account: Account) -> Iterator[str]:
    for invoice in account.invoices[:MAX_LISTED_INVOICES]:
        reason = describe_reason(invoice)
        title = f"Invoice {invoice.number} from {day(invoice.finalized_at)} for {reason}"
        yield f"- {title}: {describe_payment(account, invoice)}"
        yield from (f"  - {line.description}: {signed(line.amount)}" for line in invoice.lines)
        yield from sum_facts(invoice)
        if refund := describe_refund(account, invoice):
            yield f"  - {refund}"
    if not account.invoices:
        yield "There are no invoices."


def describe_change(before: Record, after: Record) -> str | None:
    old_plan, new_plan = (PLANS[state["access"]["plan"]].name for state in (before, after))
    old, new = before["subscription"], after["subscription"]
    if old_plan != new_plan:
        return f"The plan changed from {old_plan} to {new_plan}"
    if old is None or new is None:
        return None
    if old["seats"] != new["seats"]:
        return f"The seats changed from {old['seats']} to {new['seats']}"
    if old["cancel_at"] != new["cancel_at"]:
        ends = to_moment(new["cancel_at"])
        return f"The plan was set to end on {day(ends)}" if ends else "The cancellation was undone"
    if after["access"]["read_only"] and not before["access"]["read_only"]:
        return "The account became read only"
    return STATUS_CHANGES.get((old["status"], new["status"]))


def describe_entry(entry: Record) -> str | None:
    if entry["event"].get("source") == "evergreen":
        return OWN_STEPS.get(entry["event"]["type"])
    return describe_change(entry["before"], entry["after"])


def event_facts(entries: Iterable[Record]) -> Iterator[str]:
    told = [
        (datetime.fromisoformat(entry["at"]), text)
        for entry in entries
        if (text := describe_entry(entry))
    ]
    newest = sorted(told, key=itemgetter(0), reverse=True)[:MAX_LISTED_EVENTS]
    yield from [f"- {day(at)}: {text}" for at, text in newest] or ["Nothing happened yet."]


def facts(account: Account) -> str:
    return "\n".join(
        [
            f"Today is {day(account.time)}. The ID of this account is {account.customer.id}.",
            "",
            *plan_facts(account),
            *credit_facts(account),
            *payment_facts(account),
            "",
            "What the customer can do now:",
            *button_facts(account),
            "",
            "Invoices, newest first:",
            *invoice_facts(account),
            "",
            "What happened, newest first:",
            *event_facts(account.entries),
        ]
    )
