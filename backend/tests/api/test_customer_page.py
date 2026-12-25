from base64 import urlsafe_b64encode
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from api_tools import Api, claims_of
from saved_customers import DAY, NOW, make_subscription, save, send_receipt
from simulated_stripe import make_invoice

from evergreen.api.errors import DOCS
from evergreen.domain.customers import Customer
from evergreen.domain.invoices import DueInvoice, InvoiceStatus, LateInvoice
from evergreen.domain.plans import TEAM, Feature
from evergreen.domain.subscriptions import Status, Subscription

GUEST = claims_of("demo-1")
HOUR = timedelta(hours=1)


def me(api: Api) -> dict[str, Any]:
    answer = api.call("GET", "/v1/me", claims=GUEST)
    assert answer.status == 200
    body: dict[str, Any] = answer.body
    return body


def shown(moment: datetime | None) -> str | None:
    return moment.isoformat().replace("+00:00", "Z") if moment else None


def test_a_new_customer_is_on_the_free_plan(api: Api) -> None:
    api.table.register(Customer("demo-1", "cus_1", "clock_1", expires_at=NOW + DAY), NOW)

    page = me(api)

    assert abs(datetime.fromisoformat(page.pop("now")) - datetime.now(UTC)) < timedelta(seconds=5)
    assert page == {
        "id": "demo-1",
        "plan": "free",
        "seats": None,
        "projects": 3,
        "features": [
            {"feature": feature, "allowed": False, "read_only": False}
            for feature in ("analytics", "api_access", "export")
        ],
        "read_only": False,
        "banner": None,
        "status": None,
        "credit": 0,
        "next_payment_at": None,
        "next_payment_amount": None,
        "period_ends_at": None,
        "trial_ends_at": None,
        "ends_at": None,
        "read_only_at": None,
        "moving_to": None,
        "next_payment_fails": False,
        "experiment": None,
        "expires_at": shown(NOW + DAY),
        "version": 0,
    }


@pytest.mark.parametrize(
    ("saved", "expected"),
    [
        (
            make_subscription(),
            {"plan": "pro", "status": "active", "seats": 1, "next": 28 * DAY, "amount": 1000},
        ),
        (
            make_subscription(plan=TEAM, seats=7),
            {"plan": "team", "status": "active", "seats": 7, "next": 28 * DAY, "amount": 6000},
        ),
        (
            make_subscription(status=Status.TRIALING, period_end=NOW + DAY, trial_end=NOW + DAY),
            {
                "plan": "pro",
                "status": "trialing",
                "seats": 1,
                "next": DAY,
                "amount": 1000,
                "trial": DAY,
            },
        ),
        (
            make_subscription(cancel_at=NOW + 28 * DAY),
            {"plan": "pro", "status": "active", "seats": 1, "ends": 28 * DAY},
        ),
        (
            make_subscription(status=Status.PAST_DUE, late_invoice=LateInvoice("in_2", NOW - DAY)),
            {
                "plan": "pro",
                "status": "past_due",
                "seats": 1,
                "banner": "payment_failed",
                "read_only_at": 6 * DAY,
            },
        ),
        (
            make_subscription(
                status=Status.PAST_DUE, late_invoice=LateInvoice("in_2", NOW - 8 * DAY)
            ),
            {
                "plan": "pro",
                "status": "past_due",
                "seats": 1,
                "banner": "read_only",
                "read_only": True,
            },
        ),
        (make_subscription(status=Status.CANCELED), {"plan": "free", "status": "canceled"}),
        (
            make_subscription(due_invoice=DueInvoice(1000, 900, NOW + HOUR)),
            {"plan": "pro", "status": "active", "seats": 1, "next": HOUR, "amount": 900},
        ),
        (
            make_subscription(
                cancel_at=NOW + 28 * DAY, due_invoice=DueInvoice(1000, 1000, NOW + HOUR)
            ),
            {
                "plan": "pro",
                "status": "active",
                "seats": 1,
                "next": HOUR,
                "amount": 1000,
                "ends": 28 * DAY,
            },
        ),
    ],
    ids=[
        "pro",
        "team",
        "trial",
        "set to cancel",
        "late",
        "read only",
        "cancelled",
        "a new month",
        "cancelled in a new month",
    ],
)
def test_the_page_shows_the_plan_and_what_comes_next(
    api: Api, saved: Subscription, expected: dict[str, Any]
) -> None:
    save(api.table, saved, clock=NOW)

    page = me(api)

    def date(name: str) -> str | None:
        return shown(NOW + expected[name]) if name in expected else None

    assert page["now"] == shown(NOW)
    assert (page["plan"], page["status"]) == (expected["plan"], expected["status"])
    assert page["seats"] == expected.get("seats")
    assert (page["banner"], page["read_only"]) == (
        expected.get("banner"),
        expected.get("read_only", False),
    )
    assert page["next_payment_at"] == date("next")
    assert page["next_payment_amount"] == expected.get("amount")
    assert page["period_ends_at"] == shown(saved.period_end if expected.get("seats") else None)
    assert page["trial_ends_at"] == date("trial")
    assert page["ends_at"] == date("ends")
    assert page["read_only_at"] == date("read_only_at")


@pytest.mark.parametrize(("credit", "amount"), [(4992, 0), (980, 0), (400, 600), (-12, 1012)])
def test_a_credit_lowers_the_next_payment(api: Api, credit: int, amount: int) -> None:
    paid = make_invoice(1, NOW, InvoiceStatus.PAID)
    changed = replace(paid, id="in_2", total=-credit, amount_due=0, amount_paid=0)
    save(api.table, make_subscription(), invoices=[changed, paid])
    send_receipt(api.table, "demo-1", paid)

    page = me(api)

    assert (page["credit"], page["next_payment_amount"]) == (credit, amount)


def test_a_feature_is_checked_against_the_plan(api: Api) -> None:
    save(api.table, make_subscription())

    answers = {
        feature.value: api.call("GET", f"/v1/access/{feature}", claims=GUEST).body
        for feature in Feature
    }

    assert answers == {
        "analytics": {"feature": "analytics", "allowed": True, "read_only": False},
        "api_access": {"feature": "api_access", "allowed": False, "read_only": False},
        "export": {"feature": "export", "allowed": True, "read_only": False},
    }


def test_a_feature_that_does_not_exist_is_an_error(api: Api) -> None:
    save(api.table)

    answer = api.call("GET", "/v1/access/teleport", claims=GUEST)

    assert (answer.status, answer.body["type"]) == (422, f"{DOCS}#invalid-request")
    assert answer.body["errors"] == [
        {
            "field": "path.feature",
            "message": "Input should be 'analytics', 'api_access' or 'export'",
        }
    ]


def test_access_ends_on_time_even_when_no_event_arrived(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    save(api.table, make_subscription(cancel_at=NOW + timedelta(hours=1)))
    assert me(api)["plan"] == "pro"

    services = api.module.app.state.services
    later = replace(services, clock=lambda: NOW + timedelta(hours=1))
    monkeypatch.setattr(api.module.app.state, "services", later)

    assert me(api)["plan"] == "free"
    assert not api.call("GET", "/v1/access/export", claims=GUEST).body["allowed"]


def test_invoices_come_in_pages_with_the_newest_first(api: Api) -> None:
    invoices = [make_invoice(n, NOW + n * DAY, InvoiceStatus.PAID) for n in (3, 2, 1)]
    save(api.table, make_subscription(), invoices=invoices)

    first = api.call("GET", "/v1/invoices", claims=GUEST, query="limit=2").body
    cursor = first["next_cursor"]
    second = api.call("GET", "/v1/invoices", claims=GUEST, query=f"limit=2&cursor={cursor}").body

    assert [each["id"] for each in first["items"]] == ["in_3", "in_2"]
    assert [each["id"] for each in second["items"]] == ["in_1"]
    assert second["next_cursor"] is None
    assert second["items"][0] == {
        "id": "in_1",
        "number": "EVER-0001",
        "status": "paid",
        "finalized_at": shown(NOW + DAY),
        "reason": "subscription_cycle",
        "currency": "usd",
        "total": 1000,
        "amount_due": 1000,
        "amount_paid": 1000,
        "refunded": 0,
        "paid_at": shown(NOW + DAY),
        "lines": [{"description": "Pro (at $10.00 / month)", "amount": 1000}],
        "page_url": "https://invoice.stripe.com/i/in_1",
        "pdf_url": "https://pay.stripe.com/invoice/in_1/pdf",
    }


def test_the_timeline_says_what_every_event_changed(api: Api) -> None:
    save(api.table, make_subscription(), invoices=[make_invoice(1, NOW)])
    save(api.table, make_subscription(plan=TEAM, seats=5), invoices=[make_invoice(1, NOW)])

    page = api.call("GET", "/v1/timeline", claims=GUEST).body

    newest, oldest = page["items"]
    assert page["next_cursor"] is None
    assert (oldest["version"], newest["version"]) == (1, 2)
    assert (newest["tries"], newest["again"]) == (1, False)
    assert newest["event"] == {"source": "stripe", "type": "invoice.paid", "resource_id": "in_1"}
    assert newest["changed"] == [
        "access.features",
        "access.plan",
        "access.projects",
        "subscription.plan",
        "subscription.seats",
    ]
    assert newest["before"]["access"]["plan"] == "pro"
    assert newest["after"]["access"]["plan"] == "team"
    assert [each["id"] for each in oldest["invoices"]] == ["in_1"]
    assert newest["invoices"] == []


def test_the_timeline_also_shows_what_evergreen_did(api: Api) -> None:
    invoice = make_invoice(1, NOW, InvoiceStatus.PAID)
    save(api.table, make_subscription(), invoices=[invoice])
    send_receipt(api.table, "demo-1", invoice)

    [newest, _] = api.call("GET", "/v1/timeline", claims=GUEST).body["items"]

    assert newest["id"] == "email_payment_received_in_1"
    assert newest["event"] == {
        "source": "evergreen",
        "type": "email.payment_received",
        "resource_id": "in_1",
    }
    assert (newest["version"], newest["changed"]) == (2, [])
    assert me(api)["version"] == 2


def test_the_inbox_shows_the_newest_email_first(api: Api) -> None:
    invoices = [make_invoice(n, NOW + n * DAY, InvoiceStatus.PAID) for n in (3, 2, 1)]
    save(api.table, make_subscription(), invoices=invoices)
    for invoice in invoices:
        send_receipt(api.table, "demo-1", invoice)

    first = api.call("GET", "/v1/inbox", claims=GUEST, query="limit=2").body
    cursor = first["next_cursor"]
    second = api.call("GET", "/v1/inbox", claims=GUEST, query=f"limit=2&cursor={cursor}").body

    assert [each["at"] for each in first["items"]] == [shown(NOW + 3 * DAY), shown(NOW + 2 * DAY)]
    assert second == {
        "items": [
            {
                "id": "email_payment_received_in_1",
                "at": shown(NOW + DAY),
                "kind": "payment_received",
                "subject": "Thanks for your payment of $10.00",
                "text": "We got your payment of $10.00. Invoice EVER-0001 is on your account page.",
            }
        ],
        "next_cursor": None,
    }


def cursor(position: str) -> str:
    return urlsafe_b64encode(position.encode()).decode().rstrip("=")


@pytest.mark.parametrize(
    "bad",
    [
        "%21",
        "a",
        cursor("NOW#PROFILE"),
        cursor("#in_1"),
        cursor("2027-01-01T00:00:00+00:00#in_1#x"),
        cursor("9" * 41 + "#in_1"),
    ],
)
def test_a_made_up_cursor_is_an_error(api: Api, bad: str) -> None:
    save(api.table)

    answer = api.call("GET", "/v1/invoices", claims=GUEST, query=f"cursor={bad}")

    assert (answer.status, answer.body["type"]) == (422, f"{DOCS}#invalid-request")
    assert answer.body["errors"][0]["field"] == "query.cursor"


@pytest.mark.parametrize("limit", ["0", "101", "many"])
def test_a_page_has_between_one_and_a_hundred_items(api: Api, limit: str) -> None:
    save(api.table)

    answer = api.call("GET", "/v1/timeline", claims=GUEST, query=f"limit={limit}")

    assert answer.status == 422
    assert answer.body["errors"][0]["field"] == "query.limit"
