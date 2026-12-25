import os
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import api_tools
import pytest
from api_tools import Answer, Api, new_key
from fake_stripe import FakeStripe
from saved_questions import ask_for_a_refund, question_table
from shop import GUEST, refused
from stripe import HTTPClient, RequestsClient, StripeClient

from evergreen.adapters.stripe_billing import price_id
from evergreen.adapters.stripe_client import connect
from evergreen.adapters.stripe_payments import StripeRefunds
from evergreen.adapters.stripe_subscriptions import StripeSubscriptions
from evergreen.clock import now
from evergreen.domain.customers import Customer
from evergreen.domain.invoices import Invoice
from evergreen.domain.plans import PRO
from evergreen.domain.refunds import credit_left

SANDBOX_KEY = os.environ.get("STRIPE_SANDBOX_KEY")
CARD = "pm_card_visa"
DECLINED_CARD = "pm_card_chargeCustomerFail"


class Story:
    def __init__(self, api: Api, client: StripeClient, stripe: HTTPClient, clock_id: str) -> None:
        self.api = api
        self.client = client
        self.stripe = stripe
        self.clock_id = clock_id
        at_stripe = client.v1.customers.create({"test_clock": clock_id})
        ends = datetime.now(UTC) + timedelta(hours=24)
        self.customer = Customer("demo-1", at_stripe.id, clock_id, expires_at=ends)
        api.table.register(self.customer, datetime.now(UTC))
        self.use_card(CARD)
        self.subscription = client.v1.subscriptions.create(
            {"customer": at_stripe.id, "items": [{"price": price_id(client, PRO), "quantity": 1}]}
        )

    def use_card(self, card: str) -> None:
        customer_id = self.customer.stripe_id
        added = self.client.v1.payment_methods.attach(card, {"customer": customer_id})
        self.client.v1.customers.update(
            customer_id, {"invoice_settings": {"default_payment_method": added.id}}
        )

    def start_the_next_month(self) -> None:
        ends = self.subscription["items"].data[0].current_period_end
        clocks = self.client.v1.test_helpers.test_clocks
        clocks.advance(self.clock_id, {"frozen_time": ends + 5 * 60})
        if isinstance(self.stripe, FakeStripe):
            self.stripe.arrive(self.clock_id)
            row = self.stripe.subscriptions[self.subscription.id]
            self.stripe.start_a_month(row, finalizes_at=ends + 60 * 60)
        while clocks.retrieve(self.clock_id).status != "ready":
            time.sleep(1)

    @property
    def invoices(self) -> tuple[Invoice, ...]:
        return StripeSubscriptions(lambda: self.client).invoices(self.customer)

    @property
    def paid_for_plans(self) -> int:
        paid = sum(each.amount_paid - each.refunded for each in self.invoices)
        return paid - credit_left(self.invoices)

    def post(self, path: str, body: dict[str, Any]) -> Answer:
        headers = {"idempotency-key": new_key()}
        return self.api.call("POST", path, body=body, claims=GUEST, headers=headers)

    def preview(self, plan: str, seats: int | None = None) -> Answer:
        return self.post("/v1/subscription/preview", {"plan": plan, "seats": seats})

    def change(self, plan: str, seats: int | None = None, status: str = "done") -> tuple[int, int]:
        preview = self.preview(plan, seats).body
        changed = self.post("/v1/subscription/change", {"preview_id": preview["id"]})
        assert changed.body["status"] == status, changed.body
        assert self.invoices[0].amount_due == preview["due_today"]
        return preview["due_today"], preview["credit"]

    def refund(self, invoice: Invoice, amount: int) -> Answer:
        ask_for_a_refund(self.customer, datetime.now(UTC), invoice.id, amount)
        path = f"/v1/demo/refunds/{invoice.id}/decision"
        decided = self.post(path, {"approved": True})
        approved = question_table().refund(self.customer.id, invoice.id)
        if approved and decided.status == 200:
            StripeRefunds(lambda: self.client, now).pay_back(approved)
        return decided


@pytest.fixture
def stripe(monkeypatch: pytest.MonkeyPatch) -> HTTPClient:
    if SANDBOX_KEY is None:
        return FakeStripe()
    monkeypatch.setattr(api_tools, "KEY", SANDBOX_KEY)
    return RequestsClient(timeout=30)


@pytest.fixture
def story(api: Api, stripe: HTTPClient) -> Iterator[Story]:
    client = connect(SANDBOX_KEY or api_tools.KEY, http_client=stripe)
    clocks = client.v1.test_helpers.test_clocks
    clock = clocks.create({"frozen_time": int(time.time()), "name": "evergreen/story"})
    yield Story(api, client, stripe, clock.id)
    clocks.delete(clock.id)


def test_a_refund_between_two_changes_of_the_plan(story: Story) -> None:
    assert story.change("team", 5) == (2000, 0)
    upgrade = story.invoices[0]
    assert story.refund(upgrade, 2000).status == 200
    assert story.change("pro") == (0, 0)

    invoices = [(each.total, each.refunded) for each in story.invoices]
    assert invoices == [(0, 0), (2000, 2000), (1000, 0)]
    assert story.paid_for_plans == 1000


def test_a_refund_after_the_money_became_credit(story: Story) -> None:
    assert story.change("team", 5) == (2000, 0)
    upgrade = story.invoices[0]
    assert story.change("pro") == (0, 2000)

    assert refused(story.refund(upgrade, 2000)) == (409, "refund-too-much")
    assert story.change("team", 5) == (0, 0)
    assert story.paid_for_plans == 3000


def test_a_refund_for_a_part_of_an_upgrade(story: Story) -> None:
    assert story.change("team", 5) == (2000, 0)
    assert story.refund(story.invoices[0], 500).status == 200

    assert story.change("pro") == (0, 1500)
    assert story.paid_for_plans == 1000


def test_a_few_cents_are_paid_with_the_next_change(story: Story) -> None:
    assert story.change("team", 5) == (2000, 0)
    upgrade, month = story.invoices
    assert story.refund(upgrade, 2000).status == 200
    assert story.refund(month, 20).status == 200

    assert story.change("pro") == (0, -20)
    assert story.change("team", 5) == (2020, 0)
    assert story.paid_for_plans == 3000


def test_a_declined_change_gives_its_credit_to_the_next_one(story: Story) -> None:
    assert story.change("team", 5) == (2000, 0)
    assert story.change("pro") == (0, 2000)
    story.use_card(DECLINED_CARD)
    assert story.change("team", 10, status="payment_needed") == (3000, 0)

    story.use_card(CARD)
    assert story.change("team", 5) == (0, 0)
    assert story.paid_for_plans == 3000


def test_a_credit_that_was_used_up_is_never_refunded(story: Story) -> None:
    assert story.change("team", 10) == (5000, 0)
    upgrade = story.invoices[0]
    assert story.change("team", 5) == (0, 3000)
    assert story.post("/v1/demo/fail-payment", {}).status == 200
    assert credit_left(story.invoices) == 0
    assert story.change("pro") == (0, 2000)

    assert refused(story.refund(upgrade, 1)) == (409, "refund-too-much")


def test_a_plan_only_changes_when_its_month_is_paid(story: Story) -> None:
    story.start_the_next_month()

    assert refused(story.preview("team", 5)) == (409, "payment-due")
