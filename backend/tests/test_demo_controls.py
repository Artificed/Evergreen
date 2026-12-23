from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from api_tools import Api, new_key
from fake_stripe import RefusedError, Row, fail_with
from saved_customers import NOW, make_subscription, save
from shop import GUEST, Shop, refused

from evergreen.domain.customers import Customer

TIME = "/v1/demo/time"
DAY = timedelta(days=1)
AFTER_THE_INVOICE = timedelta(hours=1, minutes=5)


def me(shop: Shop) -> dict[str, Any]:
    body: dict[str, Any] = shop.api.call("GET", "/v1/me", claims=GUEST).body
    return body


def clock_of(shop: Shop) -> datetime:
    return datetime.fromtimestamp(shop.stripe.clocks["clock_1"]["frozen_time"], UTC)


def moves(shop: Shop) -> list[datetime]:
    asked = shop.asked("post", "test_helpers/test_clocks/clock_1/advance")
    return [datetime.fromtimestamp(int(each.fields["frozen_time"]), UTC) for each in asked]


def period_end(subscription: Row) -> datetime:
    return datetime.fromtimestamp(subscription["items"]["data"][0]["current_period_end"], UTC)


@pytest.mark.parametrize(("skip", "days"), [("day", 1), ("week", 7)])
def test_the_clock_moves_from_where_it_is(shop: Shop, skip: str, days: int) -> None:
    time = clock_of(shop)

    answer = shop.post(TIME, {"skip": skip})

    assert answer.status == 200
    assert moves(shop) == [time + days * DAY]
    assert datetime.fromisoformat(answer.body["moving_to"]) == time + days * DAY


@pytest.mark.parametrize("cancels", [False, True])
def test_the_next_renewal_is_reached_after_its_invoice_was_charged(
    shop: Shop, *, cancels: bool
) -> None:
    subscription = shop.stripe.subscribe("cus_1")
    ends = period_end(subscription)
    subscription["cancel_at"] = int(ends.timestamp()) if cancels else None

    answer = shop.post(TIME, {"skip": "renewal"})

    assert answer.status == 200
    assert moves(shop) == [ends + AFTER_THE_INVOICE]


def test_without_a_subscription_there_is_no_renewal(shop: Shop) -> None:
    shop.stripe.subscribe("cus_1", status="canceled")

    assert refused(shop.post(TIME, {"skip": "renewal"})) == (409, "no-subscription")
    assert moves(shop) == []


@pytest.mark.parametrize("body", [{"skip": "year"}, {"skip": "day", "days": 9}, {}, None])
def test_only_the_three_moves_are_possible(shop: Shop, body: dict[str, Any] | None) -> None:
    assert refused(shop.post(TIME, body)) == (422, "invalid-request")
    assert shop.stripe.asked == []


def test_the_page_can_see_where_the_clock_moves_to(shop: Shop) -> None:
    assert me(shop)["moving_to"] is None

    moving_to = shop.post(TIME, {"skip": "week"}).body["moving_to"]
    assert me(shop)["moving_to"] == moving_to

    target = datetime.fromisoformat(moving_to)
    save(shop.api.table, make_subscription(), clock=target - DAY)
    assert me(shop)["moving_to"] == moving_to

    save(shop.api.table, make_subscription(), clock=target)
    page = me(shop)
    assert (page["now"], page["moving_to"]) == (moving_to, None)


def test_a_move_that_never_arrives_is_forgotten_after_ten_minutes(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    shop.post(TIME, {"skip": "day"})
    state = shop.api.module.app.state

    later = replace(state.services, clock=lambda: datetime.now(UTC) + timedelta(minutes=10))
    monkeypatch.setattr(state, "services", later)

    assert me(shop)["moving_to"] is None


@pytest.mark.parametrize(("path", "body"), [(TIME, {"skip": "day"})])
def test_nothing_else_happens_while_the_clock_moves(
    shop: Shop, path: str, body: dict[str, str]
) -> None:
    shop.stripe.subscribe("cus_1")
    shop.post(TIME, {"skip": "day"})
    before = shop.stripe.asked.copy()

    assert refused(shop.post(path, body)) == (409, "clock-moving")
    assert [each for each in shop.stripe.asked[len(before) :] if each.method == "post"] == []

    shop.stripe.arrive("clock_1")
    assert shop.post(path, body).status == 200


def test_a_clock_that_starts_to_move_in_the_same_moment_is_not_saved(shop: Shop) -> None:
    busy = RefusedError(429, type="invalid_request_error")
    shop.stripe.before = lambda asked: (
        fail_with(busy)(asked) if asked.path.endswith("advance") else None
    )

    assert refused(shop.post(TIME, {"skip": "day"})) == (503, "billing-unavailable")
    assert me(shop)["moving_to"] is None


def test_the_same_request_moves_the_clock_once(shop: Shop) -> None:
    key = new_key()

    answers = [shop.post(TIME, {"skip": "day"}, key) for _ in range(2)]

    assert answers[0].body == answers[1].body
    assert len(moves(shop)) == 1
    assert refused(shop.post(TIME, {"skip": "week"}, key)) == (422, "key-reused")


@pytest.mark.parametrize(("path", "body"), [(TIME, {"skip": "day"})])
def test_a_customer_without_a_test_clock_has_no_demo_controls(
    api: Api, path: str, body: dict[str, str]
) -> None:
    api.table.register(Customer("demo-1", "cus_1"), NOW)

    answer = api.call("POST", path, body=body, claims=GUEST)

    assert refused(answer) == (403, "not-allowed")
    assert api.stripe.asked == []
