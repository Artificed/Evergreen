from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum

from evergreen.domain.plans import FREE, Feature, Plan
from evergreen.domain.subscriptions import Status, Subscription

GRACE = timedelta(days=7)
PAID_STATUSES = frozenset({Status.ACTIVE, Status.PAST_DUE, Status.TRIALING})


class Banner(StrEnum):
    PAYMENT_FAILED = "payment_failed"
    READ_ONLY = "read_only"


@dataclass(frozen=True, slots=True)
class Access:
    plan: Plan
    features: frozenset[Feature]
    read_only: bool = False
    banner: Banner | None = None
    valid_until: datetime | None = None


FREE_ACCESS = Access(FREE, FREE.features)


def grace_ends(subscription: Subscription) -> datetime:
    late = subscription.late_invoice
    return (late.finalized_at if late else subscription.period_start) + GRACE


def decide(
    subscription: Subscription | None, entitled: frozenset[Feature], now: datetime
) -> Access:
    if subscription is None or subscription.status not in PAID_STATUSES:
        return FREE_ACCESS
    ends = subscription.cancel_at
    if ends and now >= ends:
        return FREE_ACCESS

    plan = subscription.plan
    access = Access(plan, entitled & plan.features, valid_until=ends)
    if subscription.status is not Status.PAST_DUE:
        return access
    grace = grace_ends(subscription)
    if now >= grace:
        return replace(access, read_only=True, banner=Banner.READ_ONLY)
    return replace(
        access, banner=Banner.PAYMENT_FAILED, valid_until=min(grace, ends) if ends else grace
    )


def current(subscriptions: Iterable[Subscription], now: datetime) -> Subscription | None:
    def value(subscription: Subscription) -> tuple[bool, bool, int, datetime, str]:
        access = decide(subscription, frozenset(), now)
        return (
            access.plan is not FREE,
            not access.read_only,
            access.plan.monthly_cents,
            subscription.created,
            subscription.id,
        )

    return max(subscriptions, key=value, default=None)


def can_add_project(access: Access, projects: int) -> bool:
    limit = access.plan.projects
    return not access.read_only and (limit is None or projects < limit)


def editable_projects(access: Access, oldest_first: Sequence[str]) -> frozenset[str]:
    if access.read_only:
        return frozenset()
    return frozenset(oldest_first[: access.plan.projects])
