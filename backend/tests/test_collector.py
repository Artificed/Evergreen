import json
from collections.abc import Iterator
from io import StringIO
from types import ModuleType
from typing import Any

import boto3
import pytest
from fake_stripe import Asked, FakeStripe, RefusedError
from lambda_tools import context, load
from moto import mock_aws

from evergreen.adapters import stripe_client
from evergreen.adapters.stripe_client import StripeDownError, StripeFailedError

KEY = "rk_test_only_for_tests_7xQz"
KEY_NAME = "/evergreen/test/stripe/api-key"
MESSAGE = {
    "detail": {
        "id": "evt_card",
        "customer_id": "customer-1",
        "after": {"subscription": {"id": "sub_1"}},
    }
}


class Collector:
    def __init__(self, module: ModuleType, stripe: FakeStripe, output: StringIO) -> None:
        self.module = module
        self.stripe = stripe
        self.output = output

    def add_invoice(self, **more: Any) -> str:  # noqa: ANN401
        invoice: dict[str, Any] = {
            "id": f"in_{len(self.stripe.invoices) + 1}",
            "object": "invoice",
            "subscription": "sub_1",
            "status": "open",
            "auto_advance": True,
            "billing_reason": "subscription_cycle",
            **more,
        }
        self.stripe.invoices[invoice["id"]] = invoice
        return str(invoice["id"])

    def run(self) -> list[tuple[str, str]]:
        self.output.truncate(0)
        self.module.handler(MESSAGE, context())
        return [(line["invoice_id"], line["outcome"]) for line in self.log]

    @property
    def log(self) -> list[dict[str, Any]]:
        lines = self.output.getvalue().replace("\0", "").splitlines()
        return [json.loads(line) for line in lines]

    @property
    def tried(self) -> list[str]:
        paths = [each.path.split("/") for each in self.stripe.asked]
        return [path[1] for path in paths if path[-1] == "pay"]


@pytest.fixture
def collector(stripe: FakeStripe, monkeypatch: pytest.MonkeyPatch) -> Iterator[Collector]:
    monkeypatch.setattr(stripe_client, "RequestsClient", lambda **_: stripe)
    monkeypatch.setenv("STRIPE_KEY_PARAMETER", KEY_NAME)
    stripe_client.client_for.cache_clear()
    with mock_aws():
        boto3.client("ssm").put_parameter(Name=KEY_NAME, Value=KEY, Type="SecureString")
        module, output = load("collector"), StringIO()
        for handler in module.logger.handlers:
            monkeypatch.setattr(handler, "stream", output)
        yield Collector(module, stripe, output)
    stripe_client.client_for.cache_clear()


def test_a_new_card_pays_every_late_invoice_starting_with_the_oldest(collector: Collector) -> None:
    oldest, newest = collector.add_invoice(), collector.add_invoice()
    collector.add_invoice(status="paid")
    collector.add_invoice(subscription="sub_2")
    collector.add_invoice(auto_advance=False)
    collector.add_invoice(billing_reason="subscription_update")

    assert collector.run() == [(oldest, "paid"), (newest, "paid")]
    assert collector.tried == [oldest, newest]


def test_the_same_message_again_pays_nothing(collector: Collector) -> None:
    invoice = collector.add_invoice()
    collector.run()

    assert collector.run() == []
    assert collector.tried == [invoice]


def test_a_payment_is_tried_again_after_an_error_that_stripe_keeps(collector: Collector) -> None:
    invoice, keys = collector.add_invoice(), list[str | None]()

    def answer_the_first_key_with_an_error(asked: Asked) -> None:
        if asked.path.endswith("/pay"):
            keys.append(asked.key)
            if asked.key == keys[0]:
                raise RefusedError(500, type="api_error")

    collector.stripe.before = answer_the_first_key_with_an_error

    with pytest.raises(StripeDownError):
        collector.run()
    assert collector.run() == [(invoice, "paid")]


def test_a_card_that_fails_is_only_tried_once(collector: Collector) -> None:
    oldest = collector.add_invoice()
    collector.add_invoice()
    collector.stripe.card_works = False

    assert collector.run() == [(oldest, "declined")]
    assert collector.tried == [oldest]


def test_an_invoice_that_was_paid_in_the_same_moment_is_fine(collector: Collector) -> None:
    invoice = collector.add_invoice()

    def pay_first(asked: object) -> None:
        if str(asked).find("/pay") > 0:
            collector.stripe.invoices[invoice]["status"] = "paid"

    collector.stripe.before = pay_first

    assert collector.run() == [(invoice, "not_open")]


def test_an_invoice_that_stays_open_is_an_error(collector: Collector) -> None:
    collector.add_invoice()

    def refuse(asked: object) -> None:
        if str(asked).find("/pay") > 0:
            raise RefusedError(400, type="invalid_request_error")

    collector.stripe.before = refuse

    with pytest.raises(StripeFailedError, match="InvalidRequestError 400"):
        collector.run()


def test_the_log_leads_to_the_customer_and_the_event(collector: Collector) -> None:
    collector.add_invoice()
    collector.run()

    [line] = collector.log
    assert (line["customer_id"], line["event_id"]) == ("customer-1", "evt_card")
    assert KEY not in collector.output.getvalue()
