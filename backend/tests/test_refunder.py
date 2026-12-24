import json
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from io import StringIO
from types import ModuleType
from typing import Any

import boto3
import pytest
from fake_stripe import Asked, FakeStripe, RefusedError
from lambda_tools import context, load
from moto import mock_aws
from saved_customers import make_customer
from saved_questions import approve, ask_for_a_refund, question_table
from tables import TABLE, create_table

from evergreen.adapters import stripe_client
from evergreen.adapters.stripe_client import StripeFailedError
from evergreen.adapters.stripe_payments import StripeRefunds
from evergreen.domain.questions import Question
from evergreen.domain.refunds import RefundState

KEY = "rk_test_only_for_tests_9mWd"
KEY_NAME = "/evergreen/test/stripe/refunder-key"
NOW = datetime.now(UTC)
CUSTOMER = make_customer(expires_at=NOW + timedelta(days=1))
MESSAGE = {
    "detail": {
        "id": "refund.approved:in_1",
        "customer_id": CUSTOMER.id,
        "event": {"type": "refund.approved", "resource_id": "in_1"},
    }
}


class Refunder:
    def __init__(self, module: ModuleType, stripe: FakeStripe, output: StringIO) -> None:
        self.module = module
        self.stripe = stripe
        self.output = output
        stripe.invoices["in_1"] = {"id": "in_1", "object": "invoice", "amount_paid": 1000}

    def approved(self) -> Question:
        question = ask_for_a_refund(CUSTOMER, NOW)
        approve(CUSTOMER, question)
        return question

    def run(self) -> None:
        self.module.handler(MESSAGE, context())

    @property
    def state(self) -> RefundState:
        refund = question_table().refund(CUSTOMER.id, "in_1")
        assert refund
        return refund.state

    @property
    def paid_back(self) -> list[dict[str, Any]]:
        return list(self.stripe.credit_notes.values())

    @property
    def log(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.output.getvalue().splitlines()]


@pytest.fixture
def refunder(stripe: FakeStripe, monkeypatch: pytest.MonkeyPatch) -> Iterator[Refunder]:
    monkeypatch.setattr(stripe_client, "RequestsClient", lambda **_: stripe)
    monkeypatch.setenv("STRIPE_KEY_PARAMETER", KEY_NAME)
    monkeypatch.setenv("TABLE_NAME", TABLE)
    stripe_client.client_for.cache_clear()
    with mock_aws():
        create_table()
        question_table().register(CUSTOMER, NOW)
        boto3.client("ssm").put_parameter(Name=KEY_NAME, Value=KEY, Type="SecureString")
        module, output = load("refunder"), StringIO()
        for handler in module.logger.handlers:
            monkeypatch.setattr(handler, "stream", output)
        yield Refunder(module, stripe, output)
    stripe_client.client_for.cache_clear()


def test_an_approved_refund_is_paid_back(refunder: Refunder) -> None:
    question = refunder.approved()

    refunder.run()

    [note] = refunder.paid_back
    assert (note["invoice"], note["amount"], note["refund_amount"]) == ("in_1", "1000", "1000")
    assert note["metadata"] == {"question_id": question.id}
    assert refunder.state is RefundState.REFUNDED


def test_the_same_message_again_pays_nothing(refunder: Refunder) -> None:
    refunder.approved()
    refunder.run()
    refunder.run()

    assert len(refunder.paid_back) == 1
    assert refunder.state is RefundState.REFUNDED


def test_a_refund_that_was_made_but_not_saved_is_not_made_twice(refunder: Refunder) -> None:
    question = refunder.approved()
    made = {"id": "cn_1", "object": "credit_note", "invoice": "in_1", "refund_amount": 1000}
    other = {**made, "id": "cn_2", "refund_amount": 0, "metadata": {}}
    mine = {**made, "metadata": {"question_id": question.id}}
    refunder.stripe.credit_notes.update(cn_2=other, cn_1=mine)

    refunder.run()

    assert refunder.paid_back == [other, mine]
    assert refunder.state is RefundState.REFUNDED


def test_nobody_gets_money_before_a_person_approved_it(refunder: Refunder) -> None:
    ask_for_a_refund(CUSTOMER, NOW)

    refunder.run()

    assert refunder.paid_back == []
    assert refunder.stripe.asked == []
    assert refunder.state is RefundState.WAITING


def test_a_customer_who_is_gone_gets_nothing(refunder: Refunder) -> None:
    gone = {"detail": {**MESSAGE["detail"], "customer_id": "demo-2"}}
    refunder.module.handler(gone, context())

    assert refunder.stripe.asked == []


def test_a_refund_that_does_not_work_stays_approved_and_is_tried_again(refunder: Refunder) -> None:
    refunder.approved()

    def refuse(_: object) -> None:
        raise RefusedError(403, type="invalid_request_error", message="Not with this key")

    refunder.stripe.before = refuse
    with pytest.raises(StripeFailedError, match="PermissionError 403"):
        refunder.run()
    states = [refunder.state]

    refunder.stripe.before = lambda _: None
    refunder.run()
    assert [*states, refunder.state] == [RefundState.APPROVED, RefundState.REFUNDED]


def test_stripe_repeats_an_old_answer_for_an_hour_at_most(refunder: Refunder) -> None:
    refunder.approved()
    refund = question_table().refund(CUSTOMER.id, "in_1")
    assert refund
    times = [datetime(2026, 12, 24, *time, tzinfo=UTC) for time in ((10, 0), (10, 59), (11, 0))]
    clock = iter(times)
    refunds = StripeRefunds(refunder.module.refunds._client, lambda: next(clock))  # noqa: SLF001

    def refuse(asked: Asked) -> None:
        if asked.method == "post":
            raise RefusedError(500, type="api_error")

    refunder.stripe.before = refuse
    for _ in times:
        with pytest.raises(StripeFailedError):
            refunds.pay_back(refund)

    keys = {asked.key for asked in refunder.stripe.asked if asked.method == "post"}
    assert keys == {"refund-in_1-2026-12-24T10", "refund-in_1-2026-12-24T11"}


def test_the_log_leads_to_the_customer_but_not_to_the_key(refunder: Refunder) -> None:
    refunder.approved()
    refunder.run()

    [line] = refunder.log
    assert (line["message"], line["amount"], line["currency"]) == (
        "Paid a refund back",
        1000,
        "usd",
    )
    assert (line["customer_id"], line["invoice_id"]) == (CUSTOMER.id, "in_1")
    assert KEY not in refunder.output.getvalue()


def test_only_a_part_can_be_paid_back(refunder: Refunder) -> None:
    question = ask_for_a_refund(CUSTOMER, NOW)
    table = question_table()
    refund = table.refund(CUSTOMER.id, "in_1")
    assert refund

    refunder.module.refunds.pay_back(replace(refund, amount=400, question_id=question.id))

    assert [note["refund_amount"] for note in refunder.paid_back] == ["400"]
