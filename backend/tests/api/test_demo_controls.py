from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import boto3
import pytest
from api_tools import Api, Call, new_key
from fake_stripe import RefusedError, Row, fail_with, lose_answers
from lambda_tools import context
from saved_customers import NOW, make_subscription, save
from shop import GUEST, Shop, refused
from simulated_stripe import make_invoice
from tables import TABLE

from evergreen.adapters.stripe_client import SECONDS_TO_SAVE
from evergreen.domain.changes import Change, StoredEvent
from evergreen.domain.customers import Customer, State
from evergreen.domain.invoices import InvoiceStatus
from evergreen.domain.plans import TEAM

TIME = "/v1/demo/time"
FAIL = "/v1/demo/fail-payment"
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


def test_a_week_that_ends_with_the_trial_also_brings_the_first_payment(shop: Shop) -> None:
    ends = clock_of(shop) + 7 * DAY
    save(shop.api.table, make_subscription(period_end=ends))

    shop.post(TIME, {"skip": "week"})

    assert moves(shop) == [ends + AFTER_THE_INVOICE]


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


@pytest.mark.parametrize("cancels", [False, True])
def test_a_payment_that_is_due_already_comes_before_the_next_month(
    shop: Shop, *, cancels: bool
) -> None:
    subscription = shop.stripe.subscribe("cus_1")
    charged_at = clock_of(shop) + timedelta(minutes=40)
    shop.stripe.start_a_month(subscription, int(charged_at.timestamp()))
    ends = period_end(subscription)
    subscription["cancel_at"] = int(ends.timestamp()) if cancels else None

    shop.post(TIME, {"skip": "renewal"})

    paid = charged_at + timedelta(minutes=5)
    assert moves(shop) == [ends + AFTER_THE_INVOICE if cancels else paid]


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


@pytest.mark.parametrize(
    ("path", "body"),
    [
        (TIME, {"skip": "day"}),
        (FAIL, None),
        ("/v1/checkout", {"plan": "pro"}),
        ("/v1/portal", None),
        ("/v1/subscription/preview", {"plan": "team"}),
        ("/v1/subscription/change", {"preview_id": new_key()}),
        ("/v1/subscription/cancel", None),
        ("/v1/subscription/resume", None),
        ("/v1/demo/refunds/in_1/decision", {"approved": True}),
    ],
)
def test_nothing_else_happens_while_the_clock_moves(
    shop: Shop, path: str, body: dict[str, Any] | None
) -> None:
    subscription = shop.stripe.subscribe("cus_1")
    target = datetime.fromisoformat(shop.post(TIME, {"skip": "day"}).body["moving_to"])
    before = shop.stripe.asked.copy()

    assert refused(shop.post(path, body)) == (409, "clock-moving")
    assert shop.stripe.asked == before

    shop.stripe.arrive("clock_1")
    save(shop.api.table, make_subscription(id=subscription["id"]), clock=target)
    assert "clock-moving" not in str(shop.post(path, body).body)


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


def test_a_second_try_moves_the_clock_once_more(shop: Shop) -> None:
    time, key = clock_of(shop), new_key()

    shop.stripe.after = lose_answers
    assert refused(shop.post(TIME, {"skip": "day"}, key)) == (503, "billing-unavailable")
    shop.stripe.after = lambda _: None
    assert refused(shop.post(TIME, {"skip": "day"}, key)) == (409, "clock-moving")
    shop.stripe.arrive("clock_1")

    assert shop.post(TIME, {"skip": "day"}, key).status == 200
    assert set(moves(shop)) == {time + DAY, time + 2 * DAY}


@pytest.mark.parametrize(("path", "body"), [(TIME, {"skip": "day"}), (FAIL, None)])
def test_a_customer_without_a_test_clock_has_no_demo_controls(
    api: Api, path: str, body: dict[str, str] | None
) -> None:
    api.table.register(Customer("demo-1", "cus_1"), NOW)

    answer = api.call("POST", path, body=body, claims=GUEST)

    assert refused(answer) == (403, "not-allowed")
    assert api.stripe.asked == []


def test_the_next_payment_fails_with_another_card(shop: Shop) -> None:
    subscription = shop.stripe.subscribe("cus_1", default_payment_method="pm_checkout")
    save(shop.api.table, make_subscription(id=subscription["id"]))
    assert not me(shop)["next_payment_fails"]

    answer = shop.post(FAIL)

    assert (answer.status, answer.body) == (200, {"next_payment_fails": True})
    [card] = shop.stripe.cards.values()
    assert (card["customer"], card["card"]) == ("cus_1", {"last4": "0341"})
    assert shop.stripe.customers["cus_1"]["card"] == card["id"]
    assert subscription["default_payment_method"] is None
    assert me(shop)["next_payment_fails"]


def test_the_failing_card_is_only_added_once(shop: Shop) -> None:
    shop.stripe.subscribe("cus_1")
    shop.stripe.add(shop.stripe.cards, "pm", "payment_method", visa())

    for _ in range(2):
        assert shop.post(FAIL).status == 200

    assert [card["card"]["last4"] for card in shop.stripe.cards.values()] == ["4242", "0341"]
    assert shop.stripe.customers["cus_1"]["card"] == "pm_2"


def leave_a_credit(shop: Shop) -> Row:
    shop.pay_for(TEAM, 5)
    assert shop.change(shop.preview("pro")).status == 200
    assert shop.stripe.credit("cus_1") == 2000
    return shop.stripe.subscriptions["sub_1"]


def test_a_credit_is_used_up_first(shop: Shop) -> None:
    subscription = leave_a_credit(shop)

    for _ in range(2):
        assert shop.post(FAIL).status == 200

    [_, _, used_up] = shop.stripe.invoices.values()
    assert (used_up["status"], used_up["total"], used_up["amount_paid"]) == ("paid", 2000, 0)
    renewal = shop.stripe.bill(subscription, [("Pro", 1000)])
    assert (renewal["status"], renewal["amount_due"]) == ("open", 1000)


def test_a_credit_is_used_up_by_the_second_try(shop: Shop) -> None:
    leave_a_credit(shop)
    unavailable = RefusedError(503, type="api_error")
    shop.stripe.before = lambda asked: (
        fail_with(unavailable)(asked) if asked.path.endswith("finalize") else None
    )
    assert refused(shop.post(FAIL)) == (503, "billing-unavailable")
    assert shop.stripe.credit("cus_1") == 2000

    shop.stripe.before = lambda _: None
    assert shop.post(FAIL).status == 200
    assert shop.stripe.credit("cus_1") == 0


def test_a_credit_that_only_pays_a_part_stays(shop: Shop) -> None:
    subscription = shop.stripe.subscribe("cus_1")
    shop.stripe.charge("cus_1", [("Credit", -400)], "manual")

    assert shop.post(FAIL).status == 200

    assert shop.stripe.credit("cus_1") == 400
    assert shop.stripe.bill(subscription, [("Pro", 1000)])["status"] == "open"


def test_a_payment_only_fails_when_no_credit_pays_it(shop: Shop) -> None:
    saved = make_subscription(id=shop.stripe.subscribe("cus_1")["id"])
    paid = make_invoice(1, NOW, InvoiceStatus.PAID)
    credit = replace(paid, total=-2000, amount_due=0, amount_paid=0)
    save(shop.api.table, saved, invoices=[credit])

    shop.post(FAIL)
    assert not me(shop)["next_payment_fails"]

    save(shop.api.table, saved, invoices=[replace(credit, id="in_2", total=2000), credit])
    assert me(shop)["next_payment_fails"]


@pytest.mark.parametrize(
    ("seconds", "calls", "status"), [(0.5, 7, 200), (2, 7, 200), (4, 4, 503), (12, 2, 503)]
)
def test_a_slow_stripe_never_makes_a_request_too_long(
    shop: Shop, seconds: float, calls: int, status: int
) -> None:
    def time_left() -> float:
        return 29 - seconds * len(shop.stripe.asked)

    shop.stripe.subscribe("cus_1", default_payment_method="pm_checkout")
    run = context()
    run.get_remaining_time_in_millis = lambda: round(time_left() * 1000)

    answer = shop.api.send(Call("POST", FAIL, claims=GUEST), run)

    assert (len(shop.stripe.asked), answer.status) == (calls, status)
    assert time_left() > SECONDS_TO_SAVE
    assert shop.post(FAIL).status == 200


def visa() -> Row:
    return {"customer": "cus_1", "card": {"last4": "4242"}}


def test_another_card_ends_the_failing_payment(shop: Shop) -> None:
    subscription = shop.stripe.subscribe("cus_1")
    save(shop.api.table, make_subscription(id=subscription["id"]))
    shop.post(FAIL)
    table, now = shop.api.table, datetime.now(UTC)

    event = StoredEvent("evt_card", "customer.updated", "cus_1", now, now, new_card="pm_new")
    table.receive([event])
    customer = table.customer("demo-1", now)
    assert customer
    table.save(Change(event, customer, customer.state, now))

    assert not me(shop)["next_payment_fails"]


@pytest.mark.parametrize(
    ("subscription", "name"),
    [
        (None, "no-subscription"),
        ({"status": "past_due"}, "payment-overdue"),
        ({"cancel_at": 1900000000}, "set-to-cancel"),
    ],
)
def test_only_a_subscription_that_renews_can_fail(
    shop: Shop, subscription: dict[str, Any] | None, name: str
) -> None:
    if subscription:
        shop.stripe.subscribe("cus_1", **subscription)

    assert refused(shop.post(FAIL)) == (409, name)
    assert shop.stripe.cards == {}


def test_a_failing_card_only_counts_for_its_own_subscription(shop: Shop) -> None:
    subscription = shop.stripe.subscribe("cus_1")
    save(shop.api.table, make_subscription(id=subscription["id"]))
    shop.post(FAIL)

    save(shop.api.table, make_subscription(id="sub_new"))

    assert not me(shop)["next_payment_fails"]
    customer = shop.api.table.customer("demo-1", NOW)
    assert customer
    assert customer.failing_card
    assert not replace(customer, state=State()).next_payment_fails


def test_the_demo_controls_only_write_rows_of_the_customer(shop: Shop) -> None:
    shop.stripe.subscribe("cus_1")
    shop.post(FAIL)
    shop.post(TIME, {"skip": "day"})

    rows = boto3.client("dynamodb").scan(TableName=TABLE)["Items"]
    saved = {row["sk"]["S"]: row for row in rows if row["pk"]["S"] == "CUSTOMER#demo-1"}

    assert {"NOW#CARD", "NOW#MOVE"} <= saved.keys()
    ends = saved["NOW#PROFILE"]["expires_at"]
    assert saved["NOW#CARD"]["expires_at"] == saved["NOW#MOVE"]["expires_at"] == ends
