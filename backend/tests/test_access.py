from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from simulated_stripe import make_invoice

from evergreen.domain.access import (
    FREE_ACCESS,
    GRACE,
    Access,
    Banner,
    can_add_project,
    current,
    decide,
    editable_projects,
)
from evergreen.domain.invoices import Invoice, InvoiceStatus, LateInvoice, first_unpaid
from evergreen.domain.plans import FREE, PLANS, PRO, TEAM, Feature, Plan
from evergreen.domain.subscriptions import Status, Subscription

START = datetime(2026, 12, 1, tzinfo=UTC)
FAILED = START + timedelta(days=31, hours=1)
SECOND = timedelta(seconds=1)
ENTITLED = PRO.features


def subscription(
    status: Status = Status.ACTIVE,
    plan: Plan = PRO,
    **more: Any,  # noqa: ANN401
) -> Subscription:
    base = Subscription(
        id="sub_1",
        status=status,
        plan=plan,
        seats=1,
        created=START,
        period_start=START,
        period_end=START + timedelta(days=31),
    )
    return replace(base, **more)


def late(**more: Any) -> Subscription:  # noqa: ANN401
    return subscription(Status.PAST_DUE, late_invoice=LateInvoice("in_2", FAILED), **more)


@pytest.mark.parametrize("status", [Status.TRIALING, Status.ACTIVE])
@pytest.mark.parametrize("plan", [PRO, TEAM])
def test_a_trial_and_a_paid_subscription_give_everything_in_the_plan(
    status: Status, plan: Plan
) -> None:
    access = decide(subscription(status, plan), plan.features, START)

    assert access == Access(plan, plan.features)


def test_a_feature_that_stripe_still_lists_from_another_plan_is_not_given() -> None:
    assert decide(subscription(plan=PRO), TEAM.features, START) == Access(PRO, PRO.features)


def test_a_feature_that_stripe_does_not_list_yet_is_not_given() -> None:
    assert decide(subscription(plan=TEAM), PRO.features, START) == Access(TEAM, PRO.features)


@pytest.mark.parametrize(
    "status",
    [
        Status.UNPAID,
        Status.CANCELED,
        Status.INCOMPLETE,
        Status.INCOMPLETE_EXPIRED,
        Status.PAUSED,
    ],
)
def test_other_statuses_give_the_free_plan_even_when_stripe_still_lists_features(
    status: Status,
) -> None:
    assert decide(subscription(status), ENTITLED, START) == Access(FREE, frozenset())


def test_every_status_has_a_rule() -> None:
    plans = {status: decide(subscription(status), ENTITLED, START).plan for status in Status}

    assert {status for status, plan in plans.items() if plan is PRO} == {
        Status.TRIALING,
        Status.ACTIVE,
        Status.PAST_DUE,
    }


def test_a_customer_without_a_subscription_has_the_free_plan() -> None:
    assert decide(None, ENTITLED, START) == FREE_ACCESS


@pytest.mark.parametrize("status", [Status.TRIALING, Status.ACTIVE])
def test_a_canceled_plan_stays_until_the_period_ends(status: Status) -> None:
    ends = START + timedelta(days=31)
    canceled = subscription(status, cancel_at=ends)

    assert decide(canceled, ENTITLED, ends - SECOND) == Access(PRO, ENTITLED, valid_until=ends)
    assert decide(canceled, ENTITLED, ends) == FREE_ACCESS


@pytest.mark.parametrize("age", [timedelta(0), timedelta(days=1), GRACE - SECOND])
def test_a_failed_payment_keeps_everything_for_seven_days_with_a_banner(age: timedelta) -> None:
    assert decide(late(), ENTITLED, FAILED + age) == Access(
        PRO, ENTITLED, banner=Banner.PAYMENT_FAILED, valid_until=FAILED + timedelta(days=7)
    )


@pytest.mark.parametrize("age", [GRACE, GRACE + SECOND, timedelta(days=60)])
def test_after_seven_days_it_is_read_only(age: timedelta) -> None:
    assert decide(late(), ENTITLED, FAILED + age) == Access(
        PRO, ENTITLED, read_only=True, banner=Banner.READ_ONLY
    )


def test_a_late_subscription_that_was_canceled_ends_at_the_end_of_its_period() -> None:
    soon = FAILED + timedelta(days=2)
    later = FAILED + timedelta(days=30)

    assert decide(late(cancel_at=soon), ENTITLED, FAILED).valid_until == soon
    assert decide(late(cancel_at=later), ENTITLED, FAILED).valid_until == FAILED + GRACE
    assert decide(late(cancel_at=later), ENTITLED, FAILED + GRACE).valid_until == later
    assert decide(late(cancel_at=soon), ENTITLED, soon) == FREE_ACCESS


def test_the_period_counts_when_a_late_subscription_has_no_unpaid_invoice() -> None:
    paid_a_moment_ago = subscription(Status.PAST_DUE)

    assert decide(paid_a_moment_ago, ENTITLED, START).valid_until == START + GRACE


def invoice(number: int, status: InvoiceStatus) -> Invoice:
    return make_invoice(number, START + timedelta(days=31 * number), status)


OPEN, PAID, VOID = InvoiceStatus.OPEN, InvoiceStatus.PAID, InvoiceStatus.VOID


@pytest.mark.parametrize(
    ("newest_first", "first"),
    [
        ([], None),
        ([invoice(2, PAID), invoice(1, OPEN)], None),
        ([invoice(2, OPEN), invoice(1, PAID)], "in_2"),
        ([invoice(3, OPEN), invoice(2, OPEN), invoice(1, PAID)], "in_2"),
        ([invoice(3, OPEN), invoice(2, PAID), invoice(1, OPEN)], "in_3"),
        ([invoice(3, OPEN), invoice(2, VOID), invoice(1, OPEN)], "in_1"),
        ([invoice(2, OPEN), invoice(1, OPEN)], "in_1"),
    ],
    ids=[
        "none",
        "newest is paid",
        "one",
        "two in a row",
        "an old one was skipped",
        "one was voided",
        "all",
    ],
)
def test_the_seven_days_start_at_the_first_of_the_invoices_that_are_unpaid_in_a_row(
    newest_first: list[Invoice], first: str | None
) -> None:
    found = first_unpaid(newest_first)

    assert (found and found.id) == first


@pytest.mark.parametrize(
    ("better", "worse"),
    [
        (subscription(), subscription(Status.CANCELED, TEAM, id="sub_2")),
        (subscription(), subscription(Status.INCOMPLETE, id="sub_2", created=FAILED)),
        (subscription(plan=TEAM), subscription(id="sub_2", created=FAILED)),
        (subscription(id="sub_2", created=FAILED), subscription()),
        (subscription(), replace(late(plan=TEAM), id="sub_2")),
        (
            subscription(Status.CANCELED, id="sub_2", created=FAILED),
            subscription(Status.CANCELED, TEAM),
        ),
    ],
    ids=["canceled", "not paid yet", "bigger plan", "newest", "read only", "newest of the ended"],
)
def test_the_subscription_that_gives_the_most_access_counts(
    better: Subscription, worse: Subscription
) -> None:
    now = FAILED + GRACE

    assert current([better, worse], now) is better
    assert current([worse, better], now) is better


def test_no_subscriptions_means_no_current_one() -> None:
    assert current([], START) is None


@pytest.mark.parametrize(
    ("plan", "projects", "allowed"),
    [(FREE, 2, True), (FREE, 3, False), (PRO, 49, True), (PRO, 50, False), (TEAM, 5000, True)],
)
def test_a_project_can_be_added_below_the_limit_of_the_plan(
    plan: Plan, projects: int, *, allowed: bool
) -> None:
    access = Access(plan, plan.features)

    assert can_add_project(access, projects) is allowed
    assert can_add_project(replace(access, read_only=True), projects) is False


def test_the_oldest_projects_stay_editable_on_a_smaller_plan() -> None:
    projects = [f"project-{number}" for number in range(5)]

    assert editable_projects(Access(TEAM, TEAM.features), projects) == set(projects)
    assert editable_projects(FREE_ACCESS, projects) == {"project-0", "project-1", "project-2"}


def test_nothing_is_editable_while_the_access_is_read_only() -> None:
    access = decide(late(), ENTITLED, FAILED + GRACE)

    assert editable_projects(access, ["project-0"]) == frozenset()


def test_the_plans_have_the_limits_and_features_of_the_price_list() -> None:
    assert {plan.id: (plan.projects, plan.features) for plan in PLANS.values()} == {
        "free": (3, frozenset()),
        "pro": (50, {Feature.EXPORT, Feature.ANALYTICS}),
        "team": (None, {Feature.EXPORT, Feature.ANALYTICS, Feature.API_ACCESS}),
    }
