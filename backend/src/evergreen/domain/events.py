from dataclasses import dataclass
from datetime import datetime

HANDLED_EVENTS = frozenset(
    {
        "charge.dispute.created",
        "charge.refunded",
        "checkout.session.completed",
        "customer.subscription.created",
        "customer.subscription.deleted",
        "customer.subscription.paused",
        "customer.subscription.resumed",
        "customer.subscription.trial_will_end",
        "customer.subscription.updated",
        "customer.updated",
        "entitlements.active_entitlement_summary.updated",
        "invoice.finalization_failed",
        "invoice.marked_uncollectible",
        "invoice.paid",
        "invoice.payment_action_required",
        "invoice.payment_failed",
        "invoice.voided",
        "test_helpers.test_clock.ready",
    }
)


@dataclass(frozen=True, slots=True)
class StripeEvent:
    id: str
    type: str
    customer_id: str | None
    group: str
    created: int
    api_version: str | None
    resource_id: str | None
    charge_id: str | None
    new_card: str | None


@dataclass(frozen=True, slots=True)
class Failure:
    event_id: str
    group: str
    error: str
    tries: int
    at: datetime
