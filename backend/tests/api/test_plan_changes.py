import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import boto3
import pytest
from api_tools import Answer, Call, claims_of, new_key, saved_answers
from fake_stripe import DAY, Asked, RefusedError, fail_with, lose_answers
from saved_questions import ask_for_a_refund
from shop import CHANGE, GUEST, Shop, refused
from tables import TABLE

from evergreen.domain.customers import Customer
from evergreen.domain.plan_changes import Choice
from evergreen.domain.plans import PRO, TEAM

APPROVE = "/v1/demo/refunds/in_1/decision"


def test_a_first_checkout_for_pro_has_a_trial(shop: Shop) -> None:
    answer = shop.post("/v1/checkout", {"plan": "pro"})

    assert answer.status == 200
    assert answer.body["url"].startswith("https://checkout.stripe.com/")
    assert answer.body["trial_days"] == 7
    [asked] = shop.asked("post", "checkout/sessions")
    expires = int(asked.fields.pop("expires_at"))
    assert abs(expires - time.time() - 3600) < 5
    assert asked.fields == {
        "mode": "subscription",
        "customer": "cus_1",
        "client_reference_id": "demo-1",
        "line_items[0][price]": "price_pro",
        "line_items[0][quantity]": "1",
        "allowed_payment_method_types[0]": "card",
        "wallet_options[link][display]": "never",
        "adaptive_pricing[enabled]": "false",
        "branding_settings[display_name]": "Evergreen",
        "branding_settings[font_family]": "pt_serif",
        "branding_settings[border_style]": "rounded",
        "branding_settings[background_color]": "#ffffff",
        "branding_settings[button_color]": "#000000",
        "success_url": "https://evergreen.example.com?checkout=done",
        "cancel_url": "https://evergreen.example.com?checkout=stopped",
        "subscription_data[trial_period_days]": "7",
    }


@pytest.mark.parametrize(
    ("body", "price", "quantity"),
    [
        ({"plan": "team"}, "price_team", "5"),
        ({"plan": "team", "seats": 12}, "price_team", "12"),
        ({"plan": "pro", "seats": 1}, "price_pro", "1"),
    ],
)
def test_the_checkout_is_for_the_chosen_plan_and_seats(
    shop: Shop, body: dict[str, Any], price: str, quantity: str
) -> None:
    shop.stripe.subscribe("cus_1", status="canceled")

    answer = shop.post("/v1/checkout", body)

    [asked] = shop.asked("post", "checkout/sessions")
    assert asked.fields["line_items[0][price]"] == price
    assert asked.fields["line_items[0][quantity]"] == quantity
    assert answer.body["trial_days"] is None
    assert "subscription_data[trial_period_days]" not in asked.fields


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"plan": "free"}, "body.plan"),
        ({"plan": "pro", "seats": 2}, "body"),
        ({"plan": "team", "seats": 0}, "body.seats"),
        ({"plan": "team", "seats": 501}, "body.seats"),
        ({"plan": "team", "customer_id": "demo-2"}, "body.customer_id"),
        ({}, "body.plan"),
        (None, "body"),
    ],
)
@pytest.mark.parametrize("path", ["/v1/checkout", "/v1/subscription/preview"])
def test_a_plan_that_does_not_exist_is_refused(
    shop: Shop, path: str, body: dict[str, Any] | None, field: str
) -> None:
    answer = shop.post(path, body)

    assert refused(answer) == (422, "invalid-request")
    assert [error["field"] for error in answer.body["errors"]] == [field]
    assert shop.stripe.asked == []


@pytest.mark.parametrize("status", ["trialing", "active", "past_due", "unpaid", "paused"])
def test_a_customer_can_only_have_one_subscription(shop: Shop, status: str) -> None:
    shop.stripe.subscribe("cus_1", status=status)

    assert refused(shop.post("/v1/checkout", {"plan": "team"})) == (409, "already-subscribed")
    assert shop.asked("post", "checkout/sessions") == []


def test_a_new_checkout_closes_the_older_page_first(shop: Shop) -> None:
    shop.post("/v1/checkout", {"plan": "pro"})
    shop.post("/v1/checkout", {"plan": "team"})

    assert [page["status"] for page in shop.stripe.sessions.values()] == ["expired", "open"]
    order = [asked.path for asked in shop.stripe.asked if asked.path.startswith(("ch", "sub"))]
    assert order[-4:] == [
        "checkout/sessions",
        "checkout/sessions/cs_test_1/expire",
        "subscriptions",
        "checkout/sessions",
    ]


def test_a_page_that_is_paid_in_the_same_moment_is_not_opened_again(shop: Shop) -> None:
    shop.post("/v1/checkout", {"plan": "pro"})

    def pay(asked: Asked) -> None:
        if asked.path.endswith("/expire"):
            shop.stripe.sessions["cs_test_1"]["status"] = "complete"
            shop.stripe.subscribe("cus_1", status="trialing")

    shop.stripe.before = pay

    assert refused(shop.post("/v1/checkout", {"plan": "team"})) == (409, "already-subscribed")
    assert len(shop.stripe.sessions) == 1


def test_a_page_that_can_not_be_closed_stops_the_checkout(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    shop.post("/v1/checkout", {"plan": "pro"})
    answer = shop.stripe.answer

    def refuse(asked: Asked) -> dict[str, Any]:
        if asked.path.endswith("/expire"):
            raise RefusedError(400, type="invalid_request_error")
        return answer(asked)

    monkeypatch.setattr(shop.stripe, "answer", refuse)

    assert refused(shop.post("/v1/checkout", {"plan": "team"})) == (500, "server-error")
    assert len(shop.stripe.sessions) == 1


def test_the_portal_opens_the_page_for_a_new_card(shop: Shop) -> None:
    answer = shop.post("/v1/portal")

    assert (answer.status, answer.body) == (
        200,
        {"url": "https://billing.stripe.com/p/session/cus_1"},
    )
    [asked] = shop.asked("post", "billing_portal/sessions")
    assert asked.fields == {
        "customer": "cus_1",
        "configuration": "bpc_ours",
        "return_url": "https://evergreen.example.com",
        "flow_data[type]": "payment_method_update",
        "flow_data[after_completion][type]": "redirect",
        "flow_data[after_completion][redirect][return_url]": "https://evergreen.example.com?card=new",
    }


def test_a_new_card_from_the_portal_also_pays_for_the_subscription(shop: Shop) -> None:
    old = shop.stripe.subscribe("cus_1", status="canceled", default_payment_method="pm_old")
    current = shop.stripe.subscribe("cus_1", default_payment_method="pm_checkout")

    for _ in range(2):
        assert shop.post("/v1/portal").status == 200

    assert shop.stripe.customers["cus_1"]["card"] == "pm_checkout"
    assert current["default_payment_method"] is None
    assert old["default_payment_method"] == "pm_old"
    assert len(shop.asked("post", "customers/cus_1")) == len(shop.updates) == 1


def test_a_subscription_never_loses_its_only_card(shop: Shop) -> None:
    def fail(asked: Asked) -> None:
        if asked.path == "customers/cus_1":
            raise RefusedError(500, type="api_error")

    subscription = shop.stripe.subscribe("cus_1", default_payment_method="pm_checkout")
    shop.stripe.before = fail

    answer = shop.post("/v1/portal")

    assert refused(answer) == (503, "billing-unavailable")
    assert subscription["default_payment_method"] == "pm_checkout"


@pytest.mark.parametrize(
    ("missing", "path", "body", "name"),
    [
        ("portals", "/v1/portal", None, "customer portal"),
        ("prices", "/v1/checkout", {"plan": "pro"}, "evergreen_pro_monthly"),
    ],
)
def test_a_sandbox_without_the_plans_is_our_own_error(
    shop: Shop, missing: str, path: str, body: dict[str, str] | None, name: str
) -> None:
    setattr(shop.stripe, missing, [])

    assert refused(shop.post(path, body)) == (500, "server-error")
    assert f"MissingCatalogError: {name}" in shop.api.log[0]["exception"]


def test_an_upgrade_shows_the_price_first_and_then_charges_exactly_that(shop: Shop) -> None:
    subscription = shop.stripe.subscribe("cus_1")
    time_of_the_customer = str(shop.stripe.clocks["clock_1"]["frozen_time"])

    answer = shop.post("/v1/subscription/preview", {"plan": "team", "seats": 7})

    assert answer.status == 200
    expires = datetime.fromisoformat(answer.body.pop("expires_at"))
    assert abs(expires - datetime.now(UTC) - timedelta(minutes=15)) < timedelta(seconds=5)
    preview_id = answer.body.pop("id")
    assert answer.body == {
        "plan": "team",
        "seats": 7,
        "currency": "usd",
        "due_today": 5000,
        "credit": 0,
        "monthly_price": 6000,
        "lines": [
            {"description": "Unused time", "amount": -1000},
            {"description": "Remaining time", "amount": 6000},
        ],
        "ends_trial": False,
    }
    [asked] = shop.asked("post", "invoices/create_preview")
    assert asked.fields == {
        "customer": "cus_1",
        "subscription": subscription["id"],
        "subscription_details[items][0][id]": "si_sub_1",
        "subscription_details[items][0][price]": "price_team",
        "subscription_details[items][0][quantity]": "7",
        "subscription_details[proration_behavior]": "always_invoice",
        "subscription_details[proration_date]": time_of_the_customer,
    }

    changed = shop.change(preview_id)

    assert (changed.status, changed.body) == (
        200,
        {"status": "done", "plan": "team", "seats": 7, "payment_url": None},
    )
    [update] = shop.updates
    assert update.key == f"change-{preview_id}"
    assert update.fields == {
        "items[0][id]": "si_sub_1",
        "items[0][price]": "price_team",
        "items[0][quantity]": "7",
        "proration_behavior": "always_invoice",
        "proration_date": time_of_the_customer,
        "payment_behavior": "pending_if_incomplete",
        "expand[0]": "latest_invoice",
    }


def test_a_downgrade_costs_nothing_today_and_leaves_a_credit(shop: Shop) -> None:
    shop.stripe.subscribe("cus_1", TEAM, 5)

    answer = shop.post("/v1/subscription/preview", {"plan": "pro"})

    assert (answer.body["due_today"], answer.body["credit"]) == (0, 2000)
    assert answer.body["monthly_price"] == 1000
    assert shop.change(answer.body["id"]).body["plan"] == "pro"


@pytest.mark.parametrize(
    ("seats", "due_today", "credit"), [(5, 0, 1000), (10, 2000, 0)], ids=["all of it", "a part"]
)
def test_credit_from_before_pays_first(shop: Shop, seats: int, due_today: int, credit: int) -> None:
    shop.pay_for(TEAM, 5)
    shop.stripe.invoices["in_1"] |= {"amount_due": 4000, "amount_paid": 4000}
    assert shop.change(shop.preview("pro")).status == 200

    answer = shop.post("/v1/subscription/preview", {"plan": "team", "seats": seats}).body

    assert (answer["due_today"], answer["credit"]) == (due_today, credit)
    assert answer["lines"] == [
        {"description": "Unused time", "amount": -1000},
        {"description": "Remaining time", "amount": seats * 600},
        {"description": "Your credit", "amount": -3000},
    ]
    assert shop.change(answer["id"]).status == 200
    assert shop.stripe.invoices["in_3"]["amount_paid"] == due_today


def test_a_change_for_a_few_cents_is_paid_with_the_next_invoice(shop: Shop) -> None:
    shop.pay_for(TEAM, 5)
    shop.stripe.month_left = 0.004
    small = shop.post("/v1/subscription/preview", {"plan": "team", "seats": 10}).body
    assert [line["amount"] for line in small["lines"]] == [-12, 24]
    assert (small["due_today"], small["credit"]) == (0, -12)
    assert shop.change(small["id"]).status == 200

    shop.stripe.month_left = 1
    answer = shop.post("/v1/subscription/preview", {"plan": "team", "seats": 15}).body
    assert answer["lines"][-1] == {
        "description": "Still open from an earlier invoice",
        "amount": 12,
    }
    assert (answer["due_today"], answer["credit"]) == (3012, 0)


def test_the_next_change_gets_the_credit_of_a_declined_one(shop: Shop) -> None:
    shop.pay_for(TEAM, 5)
    assert shop.change(shop.preview("pro")).status == 200
    shop.stripe.card_works = False
    assert shop.change(shop.preview("team", 10)).body["status"] == "payment_needed"
    declined = shop.stripe.invoices["in_3"]
    assert (declined["total"], declined["amount_due"]) == (5000, 3000)

    shop.stripe.card_works = True
    answer = shop.post("/v1/subscription/preview", {"plan": "team", "seats": 10}).body

    assert (answer["due_today"], answer["credit"]) == (3000, 0)
    assert answer["lines"][-1] == {"description": "Your credit", "amount": -2000}
    assert shop.change(answer["id"]).body["status"] == "done"
    assert (declined["status"], shop.stripe.invoices["in_4"]["amount_paid"]) == ("void", 3000)


def test_a_plan_that_was_refunded_is_no_credit_for_the_next_one(shop: Shop) -> None:
    shop.pay_for(TEAM, 5)
    ask_for_a_refund(shop.customer, datetime.now(UTC), amount=3000)
    assert shop.post(APPROVE, {"approved": True}).status == 200

    preview = shop.post("/v1/subscription/preview", {"plan": "pro"}).body
    assert (preview["due_today"], preview["credit"]) == (1000, 0)
    assert preview["lines"] == [
        {"description": "Unused time", "amount": -3000},
        {"description": "Remaining time", "amount": 1000},
        {"description": "Already refunded", "amount": 3000},
    ]

    assert shop.change(preview["id"]).body["status"] == "done"
    [update] = shop.updates
    line = "add_invoice_items[0][price_data]"
    assert (update.fields[f"{line}[product]"], update.fields[f"{line}[unit_amount]"]) == (
        "evergreen_refunded",
        "3000",
    )
    assert shop.stripe.invoices["in_2"]["amount_paid"] == 1000

    back = shop.post("/v1/subscription/preview", {"plan": "team"}).body
    assert (back["due_today"], len(back["lines"])) == (2000, 2)


def test_a_refund_of_the_month_before_changes_nothing_in_this_one(shop: Shop) -> None:
    shop.pay_for(TEAM, 5)
    times = shop.stripe.invoices["in_1"]["status_transitions"]
    times |= {name: at - 31 * DAY for name, at in times.items() if at}
    [subscription] = shop.stripe.subscriptions.values()
    shop.stripe.bill(subscription, [("Team", 3000)], "subscription_cycle")
    for invoice, amount in (("in_1", 1500), ("in_2", 3000)):
        ask_for_a_refund(shop.customer, datetime.now(UTC), invoice, amount)
        answer = shop.post(f"/v1/demo/refunds/{invoice}/decision", {"approved": True})
        assert answer.status == 200

    preview = shop.post("/v1/subscription/preview", {"plan": "pro"}).body

    assert (preview["due_today"], preview["credit"]) == (1000, 0)


def test_a_refund_after_the_preview_makes_it_outdated(shop: Shop) -> None:
    shop.pay_for(TEAM, 5)
    ask_for_a_refund(shop.customer, datetime.now(UTC), amount=3000)
    preview = shop.preview("pro")

    shop.post(APPROVE, {"approved": True})

    assert refused(shop.change(preview)) == (409, "preview-outdated")
    assert shop.change(shop.preview("pro")).status == 200


def test_an_upgrade_in_the_trial_ends_the_trial(shop: Shop) -> None:
    now = int(time.time())
    shop.stripe.subscribe("cus_1", status="trialing", trial_end=now + 7 * DAY)

    answer = shop.post("/v1/subscription/preview", {"plan": "team"})
    shop.change(answer.body["id"])

    assert (answer.body["due_today"], answer.body["ends_trial"]) == (3000, True)
    [asked] = shop.asked("post", "invoices/create_preview")
    [update] = shop.updates
    assert asked.fields["subscription_details[trial_end]"] == update.fields["trial_end"] == "now"


def test_a_card_that_fails_leaves_the_plan_and_says_where_to_pay(shop: Shop) -> None:
    subscription = shop.stripe.subscribe("cus_1")
    shop.stripe.card_works = False

    answer = shop.change(shop.preview())

    assert (answer.status, answer.body) == (
        200,
        {
            "status": "payment_needed",
            "plan": "team",
            "seats": 5,
            "payment_url": "https://invoice.stripe.com/i/pay-the-change",
        },
    )
    assert subscription["items"]["data"][0]["price"]["id"] == "price_pro"


def test_two_changes_at_the_same_time_are_one_change(shop: Shop) -> None:
    shop.stripe.subscribe("cus_1")
    first, second = shop.preview(seats=5), shop.preview(seats=10)
    meanwhile: list[Answer] = []

    def send_the_other(asked: Asked) -> None:
        if asked.path == "subscriptions/sub_1" and not meanwhile:
            call = Call("POST", CHANGE, {"preview_id": second}, GUEST)
            meanwhile.extend(shop.api.together(call))

    shop.stripe.before = send_the_other
    answer = shop.change(first)

    assert (answer.status, answer.body["seats"]) == (200, 5)
    assert [refused(each) for each in meanwhile] == [(409, "change-in-progress")]
    assert len(shop.updates) == 1
    assert refused(shop.change(second)) == (409, "preview-outdated")
    assert len(shop.updates) == 1


def test_many_changes_at_once_charge_the_customer_once(shop: Shop) -> None:
    shop.stripe.subscribe("cus_1")
    previews = [shop.preview(seats=seats) for seats in range(5, 45, 5)]

    answers = shop.api.together(
        *(Call("POST", CHANGE, {"preview_id": each}, GUEST) for each in previews)
    )

    assert sorted({answer.status for answer in answers}) == [200, 409]
    assert [answer.status for answer in answers].count(200) == 1
    assert len(shop.updates) == 1


@pytest.mark.parametrize(
    "path",
    [
        "/v1/checkout",
        "/v1/portal",
        "/v1/subscription/preview",
        "/v1/subscription/cancel",
        CHANGE,
        "/v1/demo/time",
        "/v1/demo/fail-payment",
    ],
)
def test_only_one_action_of_a_customer_runs_at_a_time(shop: Shop, path: str) -> None:
    shop.stripe.subscribe("cus_1")
    body = {
        "/v1/checkout": {"plan": "pro"},
        "/v1/subscription/preview": {"plan": "team"},
        CHANGE: {"preview_id": shop.preview()},
        "/v1/demo/time": {"skip": "day"},
    }.get(path)
    changes = shop.api.module.app.state.services.subscriptions.changes

    with changes.one_at_a_time(shop.customer, datetime.now(UTC)):
        assert refused(shop.post(path, body)) == (409, "change-in-progress")
    with changes.one_at_a_time(replace(shop.customer, id="demo-2"), datetime.now(UTC)):
        assert "change-in-progress" not in str(shop.post(path, body).body)


def test_a_lock_that_was_left_behind_ends_after_a_minute(shop: Shop) -> None:
    changes = shop.api.module.app.state.services.subscriptions.changes
    now = datetime.now(UTC)
    left_behind = changes.one_at_a_time(shop.customer, now)
    left_behind.__enter__()

    with (
        pytest.raises(Exception, match="change-in-progress"),
        changes.one_at_a_time(shop.customer, now + timedelta(seconds=59)),
    ):
        pytest.fail("two changes at once")
    with changes.one_at_a_time(shop.customer, now + timedelta(seconds=60)):
        pass


def test_a_change_counts_even_when_the_lock_can_not_be_removed(shop: Shop) -> None:
    changes = shop.api.module.app.state.services.subscriptions.changes

    with changes.one_at_a_time(shop.customer, datetime.now(UTC)):
        boto3.client("dynamodb").delete_table(TableName=TABLE)


def test_the_same_key_gives_the_same_answer_and_changes_once(shop: Shop) -> None:
    shop.stripe.subscribe("cus_1")
    preview_id, key = shop.preview(), new_key()

    first, second = shop.change(preview_id, key), shop.change(preview_id, key)

    assert first.status == second.status == 200
    assert first.body == second.body
    assert len(shop.updates) == 1
    [saved] = saved_answers()
    assert saved["status"] == "COMPLETED"
    kept = datetime.fromtimestamp(int(saved["expires_at"]), UTC) - datetime.now(UTC)
    assert timedelta(hours=23) < kept <= timedelta(hours=24)


def test_the_same_key_while_the_first_request_still_runs(shop: Shop) -> None:
    shop.stripe.subscribe("cus_1")
    preview_id, headers = shop.preview(), {"idempotency-key": new_key()}
    call = Call("POST", CHANGE, {"preview_id": preview_id}, GUEST, headers)
    meanwhile: list[Answer] = []

    def send_again(asked: Asked) -> None:
        if asked.path == "subscriptions/sub_1" and not meanwhile:
            meanwhile.extend(shop.api.together(call))

    shop.stripe.before = send_again
    first = shop.api.send(call)

    assert first.status == 200
    assert [refused(answer) for answer in meanwhile] == [(409, "request-in-progress")]
    assert shop.api.send(call).body == first.body
    assert len(shop.updates) == 1


def test_a_key_can_not_be_used_for_another_request(shop: Shop) -> None:
    key = new_key()
    shop.post("/v1/checkout", {"plan": "pro"}, key)

    assert refused(shop.post("/v1/checkout", {"plan": "team"}, key)) == (422, "key-reused")
    assert shop.post("/v1/subscription/cancel", key=key).body["type"].endswith("no-subscription")


def test_a_request_that_failed_can_be_sent_again_with_the_same_key(shop: Shop) -> None:
    shop.stripe.subscribe("cus_1")
    preview_id, key = shop.preview(), new_key()

    shop.stripe.before = fail_with(ConnectionError())
    assert shop.change(preview_id, key).status == 503
    assert saved_answers() == []

    shop.stripe.before = lambda _: None
    assert shop.change(preview_id, key).status == 200


def test_a_change_that_worked_without_an_answer_is_charged_once(shop: Shop) -> None:
    subscription = shop.stripe.subscribe("cus_1")
    preview_id, key = shop.preview(), new_key()

    shop.stripe.after = lose_answers
    lost = shop.change(preview_id, key)
    invoice = subscription["latest_invoice"]
    shop.stripe.after = lambda _: None
    again = shop.change(preview_id, key)

    assert refused(lost) == (503, "billing-unavailable")
    assert "may have worked" in lost.body["detail"]
    assert (again.status, again.body["plan"]) == (200, "team")
    assert subscription["latest_invoice"] == invoice


def test_a_preview_can_be_confirmed_twice_without_a_key(shop: Shop) -> None:
    shop.stripe.subscribe("cus_1")
    preview_id = shop.preview()

    assert shop.change(preview_id).body == shop.change(preview_id).body
    assert len(shop.updates) == 1


@pytest.mark.parametrize(
    "event",
    [
        {"latest_invoice": "in_renewal"},
        {"status": "trialing"},
        {"clock": 15 * 60},
        {"period": DAY},
    ],
    ids=["a renewal", "another status", "fifteen minutes later", "another period"],
)
def test_a_preview_of_an_older_subscription_is_refused(shop: Shop, event: dict[str, Any]) -> None:
    subscription = shop.stripe.subscribe("cus_1")
    preview_id = shop.preview()

    shop.stripe.clocks["clock_1"]["frozen_time"] += event.pop("clock", 0)
    subscription["items"]["data"][0]["current_period_start"] += event.pop("period", 0)
    subscription |= event

    assert refused(shop.change(preview_id)) == (409, "preview-outdated")
    assert shop.updates == []


def test_a_preview_lasts_fifteen_minutes(shop: Shop) -> None:
    shop.stripe.subscribe("cus_1")
    preview_id = shop.preview()
    subscriptions = shop.api.module.app.state.services.subscriptions
    customer = shop.api.table.customer("demo-1", datetime.now(UTC))
    assert customer

    assert subscriptions.change(customer, preview_id) == (Choice(TEAM, 5), None)
    later = replace(subscriptions, clock=lambda: datetime.now(UTC) + timedelta(minutes=15))
    with pytest.raises(Exception, match="preview-gone"):
        later.change(customer, preview_id)


def test_a_preview_that_does_not_exist_is_refused(shop: Shop) -> None:
    shop.stripe.subscribe("cus_1")

    assert refused(shop.change(str(uuid4()))) == (409, "preview-gone")
    assert refused(shop.change("PREVIEW")) == (422, "invalid-request")


@pytest.mark.parametrize(
    ("more", "reason"),
    [
        ({"status": "past_due"}, "payment-overdue"),
        ({"cancel_at": 1800000000}, "set-to-cancel"),
        ({"status": "canceled"}, "no-subscription"),
        ({"status": "unpaid"}, "no-subscription"),
        ({}, "same-plan"),
    ],
)
def test_a_plan_can_not_change_in_every_state(
    shop: Shop, more: dict[str, Any], reason: str
) -> None:
    shop.stripe.subscribe("cus_1", PRO, **more)
    wanted = {"plan": "pro" if reason == "same-plan" else "team"}

    assert refused(shop.post("/v1/subscription/preview", wanted)) == (409, reason)


def test_the_plan_can_not_change_until_a_new_month_is_paid(shop: Shop) -> None:
    subscription = shop.stripe.subscribe("cus_1")
    before = shop.preview()
    charged_at = shop.stripe.clocks["clock_1"]["frozen_time"] + 40 * 60
    shop.stripe.start_a_month(subscription, charged_at)

    asked = shop.post("/v1/subscription/preview", {"plan": "team"})
    assert refused(asked) == refused(shop.change(before)) == (409, "payment-due")
    assert shop.updates == []

    [draft] = [each for each in shop.stripe.invoices.values() if each["status"] == "draft"]
    draft |= {"status": "paid", "automatically_finalizes_at": None}
    assert shop.change(shop.preview()).body["status"] == "done"


def test_a_customer_without_a_subscription_has_nothing_to_change(shop: Shop) -> None:
    for path, body in {
        "/v1/subscription/preview": {"plan": "team"},
        "/v1/subscription/cancel": None,
        "/v1/subscription/resume": None,
    }.items():
        assert refused(shop.post(path, body)) == (409, "no-subscription")


def test_a_cancellation_waits_for_the_end_of_the_period_and_can_be_undone(shop: Shop) -> None:
    subscription = shop.stripe.subscribe("cus_1")
    ends = datetime.fromtimestamp(subscription["items"]["data"][0]["current_period_end"], UTC)

    cancelled = shop.post("/v1/subscription/cancel")
    again = shop.post("/v1/subscription/cancel")
    resumed = shop.post("/v1/subscription/resume")

    assert cancelled.status == again.status == 200
    assert datetime.fromisoformat(cancelled.body["ends_at"]) == ends
    assert again.body == cancelled.body
    assert (resumed.status, resumed.body) == (200, {"ends_at": None})
    assert [update.fields for update in shop.updates] == [
        {"cancel_at_period_end": "true"},
        {"cancel_at_period_end": "false"},
    ]


def test_a_late_customer_can_still_cancel(shop: Shop) -> None:
    shop.stripe.subscribe("cus_1", status="past_due")

    assert shop.post("/v1/subscription/cancel").status == 200


def test_a_rate_limit_at_stripe_is_a_503(shop: Shop, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(_: Asked) -> dict[str, Any]:
        raise RefusedError(429, message="Test clock advancement underway")

    monkeypatch.setattr(shop.stripe, "answer", refuse)

    answer = shop.post("/v1/subscription/cancel")

    assert refused(answer) == (503, "billing-unavailable")
    assert "few seconds" in answer.body["detail"]
    assert "Test clock advancement" not in str(shop.api.log)
    [line] = [line for line in shop.api.log if "RateLimitError 429 req_fake" in str(line)]
    assert line["level"] == "WARNING"


def test_a_customer_without_a_clock_uses_the_real_time(shop: Shop) -> None:
    shop.api.table.register(Customer("customer-2", "cus_2"), datetime.now(UTC))
    shop.stripe.subscribe("cus_2")

    claims = claims_of("customer-2")
    body = {"plan": "team", "seats": 5}
    shop.api.call("POST", "/v1/subscription/preview", body=body, claims=claims)

    [asked] = shop.asked("post", "invoices/create_preview")
    asked_for = int(asked.fields["subscription_details[proration_date]"])
    assert abs(asked_for - time.time()) < 5
