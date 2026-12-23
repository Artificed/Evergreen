from datetime import datetime, timedelta

from evergreen.domain import emails
from evergreen.domain.changes import OwnEvent
from evergreen.domain.invoices import InvoiceStatus
from evergreen.domain.plan_changes import TRIAL_DAYS, Choice
from evergreen.domain.records import Record, read_subscription
from evergreen.domain.subscriptions import Status, Subscription

DAY = timedelta(days=1)
TOLD_BEFORE_THE_END = 3 * DAY


def payment_received(invoice: Record) -> OwnEvent | None:
    if invoice["status"] != InvoiceStatus.PAID or not invoice["amount_paid"]:
        return None
    paid_at = datetime.fromisoformat(invoice["paid_at"])
    email = emails.payment_received(invoice["amount_paid"], invoice["number"])
    return OwnEvent("email.payment_received", invoice["id"], paid_at, email)


def trial_ending(subscription: Subscription) -> OwnEvent | None:
    ends = subscription.trial_end
    if ends is None or subscription.cancel_at:
        return None
    if round((ends - subscription.created) / DAY) < TRIAL_DAYS:
        return None
    monthly = Choice(subscription.plan, subscription.seats).monthly_cents
    email = emails.trial_ending(subscription.plan, monthly, ends)
    return OwnEvent("email.trial_ending", subscription.id, ends - TOLD_BEFORE_THE_END, email)


def subscription_ended(subscription: Subscription) -> OwnEvent | None:
    if subscription.status is not Status.CANCELED or subscription.ended_at is None:
        return None
    ended_at, unpaid = subscription.ended_at, subscription.cancel_reason == "payment_failed"
    email = emails.subscription_ended(subscription.plan, ended_at, unpaid=unpaid)
    return OwnEvent("email.subscription_ended", subscription.id, ended_at, email)


def emails_in(message: Record) -> list[OwnEvent]:
    found = [payment_received(invoice) for invoice in message["invoices"]]
    if record := message["after"]["subscription"]:
        subscription = read_subscription(record)
        if message["event"]["type"] == "customer.subscription.trial_will_end":
            found.append(trial_ending(subscription))
        if "subscription.status" in message["changed"]:
            found.append(subscription_ended(subscription))
    return [each for each in found if each]
