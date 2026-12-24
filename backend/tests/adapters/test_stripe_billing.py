import json
import logging
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import pytest
from fake_stripe import listed
from stripe import APIConnectionError, HTTPClient
from stripe_payloads import PERSONAL

from evergreen.adapters import stripe_client
from evergreen.adapters.stripe_billing import StripeBilling, UnknownProductError
from evergreen.adapters.stripe_client import StripeBusyError, StripeDownError, StripeFailedError
from evergreen.domain.customers import Customer, Latest, State
from evergreen.domain.invoices import DueInvoice, Invoice, InvoiceStatus, LateInvoice, Line
from evergreen.domain.plans import PRO, TEAM, Feature
from evergreen.domain.subscriptions import Status, Subscription
from evergreen.errors import TemporaryError

CUSTOMER = Customer("customer-1", stripe_id="cus_1")
ON_A_CLOCK = Customer("customer-1", stripe_id="cus_1", clock_id="clock_1")
CREATED, PERIOD_END, NOW = 1797928049, 1800606449, 1800616449
CLOCK = {"id": "clock_1", "object": "test_helpers.test_clock", "frozen_time": NOW}


def at(seconds: int) -> datetime:
    return datetime.fromtimestamp(seconds, UTC)


def item(product: str = "evergreen_pro", quantity: int = 1) -> dict[str, Any]:
    return {
        "id": "si_1",
        "object": "subscription_item",
        "current_period_start": CREATED,
        "current_period_end": PERIOD_END,
        "price": {"id": "price_1", "object": "price", "product": product},
        "quantity": quantity,
    }


def subscription(**changes: Any) -> dict[str, Any]:  # noqa: ANN401
    items = changes.pop("items", [item()])
    return {
        "id": "sub_1",
        "object": "subscription",
        "status": "active",
        "created": CREATED,
        "customer": "cus_1",
        "cancel_at": None,
        "cancellation_details": {"reason": None},
        "ended_at": None,
        "trial_end": None,
        "test_clock": None,
        "items": {"object": "list", "data": items, "has_more": False},
        **changes,
    }


def invoice(
    number: int, status: str, reason: str | None = None, subscription_id: str | None = "sub_1"
) -> dict[str, Any]:
    details = {"subscription": subscription_id}
    return {
        "id": f"in_{number}",
        "object": "invoice",
        "number": f"EVER-{number}",
        "parent": {"subscription_details": details} if subscription_id else None,
        "status": status,
        "status_details": {"uncollectible": {"reason": reason}} if reason else None,
        "status_transitions": {
            "finalized_at": None if status == "draft" else CREATED + number,
            "paid_at": NOW if status == "paid" else None,
        },
        "automatically_finalizes_at": None,
        "billing_reason": "subscription_cycle",
        "currency": "usd",
        "total": 1000,
        "amount_due": 1000,
        "amount_paid": 1000 if status == "paid" else 0,
        "post_payment_credit_notes_amount": 0,
        "lines": {
            "object": "list",
            "has_more": False,
            "data": [
                {"object": "line_item", "amount": 1500, "description": "Seven seats of Team"},
                {"object": "line_item", "amount": -500, "description": None},
            ],
        },
        "hosted_invoice_url": f"https://invoice.stripe.com/i/in_{number}",
        "invoice_pdf": f"https://pay.stripe.com/invoice/in_{number}/pdf",
    }


class FakeBilling(HTTPClient):
    name = "fake"

    def __init__(self, **rows: list[dict[str, Any]]) -> None:
        super().__init__()
        self.rows = rows
        self.refused: dict[str, str] = {}
        self.broken: tuple[str, int] | None = None
        self.asked: list[tuple[str, dict[str, str]]] = []

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str] | None,  # noqa: ARG002
        post_data: Any = None,  # noqa: ANN401, ARG002
        **_: object,
    ) -> tuple[str, int, Mapping[str, str]]:
        assert method == "get"
        parts = urlsplit(url)
        path = parts.path.removeprefix("/v1/")
        self.asked.append((path, dict(parse_qsl(parts.query))))
        if self.broken:
            return *self.broken, {}
        if path in self.refused:
            error = {"code": self.refused[path], "message": f"{PERSONAL[0]} is not valid"}
            return json.dumps({"error": error}), 400, {}
        match path.split("/"):
            case ["test_helpers", "test_clocks", "clock_1"]:
                answer: dict[str, Any] = CLOCK
            case ["charges", charge]:
                [answer] = [row for row in self.rows["charges"] if row["id"] == charge]
            case [*_, kind]:
                answer = listed(self.rows.get(kind, []))
        return json.dumps(answer), 200, {}


def latest(server: FakeBilling, customer: Customer = CUSTOMER) -> Latest:
    client = stripe_client.connect("rk_test_fake", http_client=server)
    return StripeBilling(lambda: client).latest(customer)


def test_a_customer_without_anything_in_stripe() -> None:
    server = FakeBilling()

    assert latest(server) == Latest()
    assert sorted(server.asked, key=lambda asked: asked[0], reverse=True) == [
        (
            "subscriptions",
            {
                "customer": "cus_1",
                "status": "all",
                "limit": "100",
                "expand[0]": "data.test_clock",
            },
        ),
        ("invoices", {"customer": "cus_1", "limit": "50"}),
        ("entitlements/active_entitlements", {"customer": "cus_1", "limit": "100"}),
    ]


def test_every_subscription_is_read_with_its_plan_and_dates() -> None:
    server = FakeBilling(
        subscriptions=[
            subscription(items=[item("evergreen_team", 7)], cancel_at=PERIOD_END),
            subscription(id="sub_0", status="trialing", trial_end=PERIOD_END),
        ],
        active_entitlements=[
            {"object": "entitlements.active_entitlement", "id": key, "lookup_key": key}
            for key in ("export", "analytics", "a_feature_we_do_not_know")
        ],
    )

    team = Subscription(
        id="sub_1",
        status=Status.ACTIVE,
        plan=TEAM,
        seats=7,
        created=at(CREATED),
        period_start=at(CREATED),
        period_end=at(PERIOD_END),
        cancel_at=at(PERIOD_END),
    )
    trial = Subscription(
        id="sub_0",
        status=Status.TRIALING,
        plan=PRO,
        seats=1,
        created=at(CREATED),
        period_start=at(CREATED),
        period_end=at(PERIOD_END),
        trial_end=at(PERIOD_END),
    )
    assert latest(server) == Latest(
        (team, trial), frozenset({Feature.EXPORT, Feature.ANALYTICS}), clock=None
    )


@pytest.mark.parametrize(
    ("newest_first", "number"),
    [
        ([invoice(2, "open"), invoice(1, "paid")], 2),
        ([invoice(4, "draft"), invoice(3, "open"), invoice(2, "open"), invoice(1, "paid")], 2),
        ([invoice(3, "open"), invoice(2, "void"), invoice(1, "open")], 1),
        ([invoice(2, "uncollectible", "max_payment_attempts"), invoice(1, "paid")], 2),
        ([invoice(3, "open"), invoice(2, "uncollectible", "user_forgiven")], 3),
        ([invoice(3, "open", subscription_id="sub_2"), invoice(2, "open")], 2),
        ([invoice(3, "open", subscription_id=None), invoice(2, "open")], 2),
        ([invoice(2, "paid"), invoice(1, "open")], None),
    ],
    ids=[
        "one",
        "two and a draft",
        "one was voided",
        "given up",
        "forgiven",
        "another subscription",
        "without a subscription",
        "just paid",
    ],
)
def test_a_late_subscription_knows_its_first_unpaid_invoice(
    newest_first: list[dict[str, Any]], number: int | None
) -> None:
    server = FakeBilling(subscriptions=[subscription(status="past_due")], invoices=newest_first)

    [late] = latest(server).subscriptions

    assert late.late_invoice == (number and LateInvoice(f"in_{number}", at(CREATED + number)))


def test_invoices_are_in_the_order_of_their_payment_and_not_of_their_creation() -> None:
    waited, change = invoice(3, "open"), {**invoice(2, "paid"), "number": "EVER-2"}
    same_moment = {**invoice(1, "paid"), "id": "in_z"}
    same_moment["status_transitions"] = change["status_transitions"]
    server = FakeBilling(
        subscriptions=[subscription(status="past_due")], invoices=[change, waited, same_moment]
    )

    found = latest(server)

    assert [each.id for each in found.invoices] == ["in_3", "in_2", "in_z"]
    assert found.subscriptions[0].late_invoice == LateInvoice("in_3", at(CREATED + 3))


@pytest.mark.parametrize(("amount_due", "is_charged"), [(700, 700), (50, 50), (49, 0), (0, 0)])
def test_the_draft_of_a_renewal_is_the_next_payment(amount_due: int, is_charged: int) -> None:
    draft = {**invoice(2, "draft"), "amount_due": amount_due, "automatically_finalizes_at": NOW}
    server = FakeBilling(
        subscriptions=[subscription()],
        invoices=[draft, invoice(1, "paid")],
    )

    found = latest(server)

    assert found.subscriptions[0].due_invoice == DueInvoice(1000, is_charged, at(NOW))
    assert [each.id for each in found.invoices] == ["in_1"]


@pytest.mark.parametrize(
    "draft",
    [
        invoice(2, "draft"),
        {**invoice(2, "draft", subscription_id="sub_2"), "automatically_finalizes_at": NOW},
        {**invoice(2, "draft", subscription_id=None), "automatically_finalizes_at": NOW},
    ],
    ids=["not charged by itself", "another subscription", "without a subscription"],
)
def test_other_drafts_are_no_payment(draft: dict[str, Any]) -> None:
    server = FakeBilling(subscriptions=[subscription()], invoices=[draft, invoice(1, "paid")])

    assert latest(server).subscriptions[0].due_invoice is None


def test_a_subscription_that_ended_says_when_and_why() -> None:
    server = FakeBilling(
        subscriptions=[
            subscription(
                status="canceled",
                cancellation_details={"reason": "payment_failed"},
                ended_at=NOW,
            )
        ]
    )

    [ended] = latest(server).subscriptions

    assert (ended.cancel_reason, ended.ended_at) == ("payment_failed", at(NOW))


def test_every_invoice_that_is_final_is_read() -> None:
    server = FakeBilling(
        invoices=[
            invoice(4, "draft"),
            invoice(3, "paid") | {"post_payment_credit_notes_amount": 400},
            invoice(2, "open"),
            invoice(1, "void"),
        ]
    )

    paid, newest, voided = latest(server).invoices

    assert (paid.id, paid.status, paid.paid_at) == ("in_3", InvoiceStatus.PAID, at(NOW))
    assert (paid.refunded, newest.refunded) == (400, 0)

    assert newest == Invoice(
        id="in_2",
        number="EVER-2",
        subscription_id="sub_1",
        status=InvoiceStatus.OPEN,
        unpaid=True,
        finalized_at=at(CREATED + 2),
        reason="subscription_cycle",
        currency="usd",
        total=1000,
        amount_due=1000,
        amount_paid=0,
        lines=(Line("Seven seats of Team", 1500), Line("", -500)),
        page_url="https://invoice.stripe.com/i/in_2",
        pdf_url="https://pay.stripe.com/invoice/in_2/pdf",
    )
    assert (voided.id, voided.status, voided.unpaid) == ("in_1", InvoiceStatus.VOID, False)


def test_the_time_of_a_test_clock_comes_with_the_subscription() -> None:
    server = FakeBilling(subscriptions=[subscription(test_clock=CLOCK)])

    assert latest(server, ON_A_CLOCK).clock == at(NOW)
    assert ("test_helpers/test_clocks/clock_1", {}) not in server.asked


def test_the_clock_is_asked_when_there_is_no_subscription_yet() -> None:
    server = FakeBilling()

    assert latest(server, ON_A_CLOCK).clock == at(NOW)
    assert server.asked[-1] == ("test_helpers/test_clocks/clock_1", {})


def test_a_deleted_customer_keeps_the_last_time_of_its_clock() -> None:
    server = FakeBilling(subscriptions=[subscription(status="canceled", test_clock="clock_1")])
    server.refused = {
        "entitlements/active_entitlements": "resource_missing",
        "test_helpers/test_clocks/clock_1": "resource_missing",
    }
    customer = replace(ON_A_CLOCK, state=State(clock=at(NOW)))

    found = latest(server, customer)

    assert found.subscriptions[0].status is Status.CANCELED
    assert found.entitled == frozenset()
    assert found.clock == at(NOW)


@pytest.mark.parametrize(
    "path", ["entitlements/active_entitlements", "test_helpers/test_clocks/clock_1"]
)
def test_other_errors_of_stripe_are_not_temporary(path: str) -> None:
    server = FakeBilling()
    server.refused = {path: "parameter_invalid"}

    with pytest.raises(
        StripeFailedError, match="InvalidRequestError 400 parameter_invalid"
    ) as error:
        latest(server, ON_A_CLOCK)

    assert not isinstance(error.value, TemporaryError)


@pytest.mark.parametrize(
    ("body", "status", "text"),
    [
        ('{"error": {"type": "api_error"}}', 500, "APIError 500"),
        ("<html>Service Unavailable</html>", 503, "APIError 503"),
        ("<html>We'll be right back</html>", 200, "APIError 200"),
    ],
)
def test_an_outage_passes_by_itself(body: str, status: int, text: str) -> None:
    server = FakeBilling()
    server.broken = body, status

    with pytest.raises(StripeDownError, match=text) as error:
        latest(server)

    assert isinstance(error.value, TemporaryError)


def test_an_answer_that_does_not_arrive_passes_by_itself() -> None:
    class Unreachable(FakeBilling):
        def request(self, *_: object, **__: object) -> tuple[str, int, Mapping[str, str]]:
            raise APIConnectionError("Connection reset")  # type: ignore[no-untyped-call]

    with pytest.raises(StripeDownError, match="APIConnectionError"):
        latest(Unreachable())


def test_too_many_requests_pass_by_themselves() -> None:
    server = FakeBilling()
    server.broken = '{"error": {"code": "rate_limit"}}', 429

    with pytest.raises(StripeBusyError, match="RateLimitError 429"):
        latest(server)


def test_the_message_of_an_error_stays_out_of_the_logs(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    server = FakeBilling()
    server.refused = {"entitlements/active_entitlements": "parameter_invalid"}

    with pytest.raises(StripeFailedError) as error:
        latest(server)

    assert caplog.text == ""
    assert PERSONAL[0] not in str(error.value)


def test_a_product_that_is_not_ours_is_an_error() -> None:
    server = FakeBilling(subscriptions=[subscription(items=[item("prod_other")])])

    with pytest.raises(UnknownProductError, match="sub_1"):
        latest(server)


def test_an_extra_item_does_not_hide_the_plan() -> None:
    server = FakeBilling(subscriptions=[subscription(items=[item("prod_other"), item()])])

    assert latest(server).subscriptions[0].plan is PRO


@pytest.mark.parametrize("customer", ["cus_1", None])
def test_a_charge_leads_to_its_customer(customer: str | None) -> None:
    server = FakeBilling(charges=[{"id": "ch_1", "object": "charge", "customer": customer}])
    client = stripe_client.connect("rk_test_fake", http_client=server)

    assert StripeBilling(lambda: client).customer_of_charge("ch_1") == customer


def test_the_library_does_not_log_what_it_asks(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        latest(FakeBilling())

    assert caplog.records == []


def test_an_address_in_a_warning_of_urllib3_stays_out_of_the_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO):
        logging.getLogger("urllib3.connection").warning("/v1/customers/cus_1")

    assert caplog.records == []
