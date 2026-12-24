import json
import time
from base64 import b64encode
from collections.abc import Iterator
from io import StringIO
from types import ModuleType
from typing import Any

import boto3
import pytest
from botocore.awsrequest import AWSPreparedRequest, AWSResponse
from botocore.compat import HTTPHeaders
from botocore.exceptions import EndpointConnectionError
from lambda_tools import context, load
from moto import mock_aws
from moto.core.botocore_stubber import MockRawResponse
from stripe import WebhookSignature
from stripe_payloads import CUSTOMER, PERSONAL, as_body, stripe_event
from tables import TABLE, create_table, read_rows

SECRET = "whsec_only_for_tests_9zQx"  # noqa: S105
OTHER_SECRET = "whsec_of_another_endpoint"  # noqa: S105
SECRET_NAME = "/evergreen/test/stripe-webhook-secret"  # noqa: S105


def sign(body: str, secret: str = SECRET, age: int = 0) -> str:
    return str(WebhookSignature.generate_signature_header(body, secret, int(time.time()) - age))


class Broken:
    def fail(self, *_: object) -> int:
        raise EndpointConnectionError(endpoint_url="https://aws.example.com")

    save = send = fail


class Webhook:
    def __init__(self, module: ModuleType, queue_url: str, output: StringIO) -> None:
        self.module = module
        self.output = output
        self._queue_url = queue_url
        self._sqs = boto3.client("sqs")

    def post(self, body: str, headers: dict[str, str], *, encoded: bool = False) -> int:
        request = {
            "version": "2.0",
            "routeKey": "POST /webhooks/stripe",
            "rawPath": "/webhooks/stripe",
            "rawQueryString": "",
            "headers": {"content-type": "application/json; charset=utf-8", **headers},
            "requestContext": {"requestId": "request-1"},
            "body": b64encode(body.encode()).decode() if encoded else body,
            "isBase64Encoded": encoded,
        }
        response: dict[str, int] = self.module.handler(request, context())
        return response["statusCode"]

    def deliver(self, event: dict[str, Any], *, encoded: bool = False) -> int:
        body = as_body(event)
        return self.post(body, {"stripe-signature": sign(body)}, encoded=encoded)

    def stored(self) -> list[dict[str, Any]]:
        return read_rows()

    def queued(self) -> list[Any]:
        answer = self._sqs.receive_message(
            QueueUrl=self._queue_url,
            MaxNumberOfMessages=10,
            MessageSystemAttributeNames=["MessageGroupId"],
        )
        return [
            (message["Attributes"]["MessageGroupId"], json.loads(message["Body"]))
            for message in answer.get("Messages", [])
        ]


@pytest.fixture
def webhook(monkeypatch: pytest.MonkeyPatch) -> Iterator[Webhook]:
    with mock_aws():
        create_table()
        queue_url = boto3.client("sqs").create_queue(
            QueueName="evergreen-test-events.fifo", Attributes={"FifoQueue": "true"}
        )["QueueUrl"]
        boto3.client("ssm").put_parameter(Name=SECRET_NAME, Value=SECRET, Type="SecureString")

        monkeypatch.setenv("TABLE_NAME", TABLE)
        monkeypatch.setenv("QUEUE_URL", queue_url)
        monkeypatch.setenv("STRIPE_WEBHOOK_SECRET_PARAMETER", SECRET_NAME)
        module, output = load("webhook"), StringIO()
        for handler in module.logger.handlers:
            monkeypatch.setattr(handler, "stream", output)
        yield Webhook(module, queue_url, output)


@pytest.mark.parametrize("encoded", [False, True])
def test_a_signed_event_is_stored_and_queued_for_its_customer(
    webhook: Webhook, *, encoded: bool
) -> None:
    event = stripe_event()

    assert webhook.deliver(event, encoded=encoded) == 200

    [row] = webhook.stored()
    assert not any(private in str(row) for private in PERSONAL)
    assert (row["pk"], row["type"], row["group"]) == ("EVENT#evt_1", event["type"], CUSTOMER)
    assert (row["resource_id"], row["charge_id"], row["new_card"]) == ("sub_1", None, None)
    assert row["deliveries"] == 1
    assert webhook.queued() == [(CUSTOMER, {"event_id": "evt_1", "type": event["type"]})]


def test_an_event_is_kept_until_stripe_can_not_send_it_again(webhook: Webhook) -> None:
    webhook.deliver(stripe_event())

    [row] = webhook.stored()
    assert 29.9 < (int(row["expires_at"]) - time.time()) / 86400 <= 30


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"stripe-signature": ""},
        {"stripe-signature": "nonsense"},
        {"stripe-signature": sign(as_body(stripe_event()), secret=OTHER_SECRET)},
        {"stripe-signature": sign("another body")},
        {"stripe-signature": sign(as_body(stripe_event()), age=301)},
        {"stripe-signature": sign(as_body(stripe_event())).replace("v1=", "v0=")},
    ],
    ids=["missing", "empty", "malformed", "other secret", "other body", "too old", "test scheme"],
)
def test_a_wrong_signature_is_a_400_and_nothing_is_stored(
    webhook: Webhook, headers: dict[str, str]
) -> None:
    assert webhook.post(as_body(stripe_event()), headers) == 400
    assert webhook.stored() == []
    assert webhook.queued() == []


def test_a_body_that_is_not_text_is_a_400(webhook: Webhook) -> None:
    request = {
        "headers": {"stripe-signature": sign("x")},
        "requestContext": {"requestId": "request-1"},
        "body": b64encode(b"\xff\xfe").decode(),
        "isBase64Encoded": True,
    }
    assert webhook.module.handler(request, context())["statusCode"] == 400


def test_a_live_event_is_refused(webhook: Webhook) -> None:
    assert webhook.deliver(stripe_event(livemode=True)) == 400
    assert webhook.stored() == []
    assert webhook.queued() == []


@pytest.mark.parametrize(
    "kind",
    [
        "charge.dispute.created",
        "charge.refunded",
        "checkout.session.completed",
        "customer.subscription.created",
        "customer.subscription.deleted",
        "customer.subscription.paused",
        "customer.subscription.resumed",
        "customer.subscription.trial_will_end",
        "customer.subscription.updated",
        "customer.updated",
        "entitlements.active_entitlement_summary.updated",
        "invoice.finalization_failed",
        "invoice.marked_uncollectible",
        "invoice.paid",
        "invoice.payment_action_required",
        "invoice.payment_failed",
        "invoice.voided",
        "test_helpers.test_clock.ready",
    ],
)
def test_an_event_that_can_change_an_account_is_stored_and_queued(
    webhook: Webhook, kind: str
) -> None:
    assert webhook.deliver(stripe_event(kind)) == 200
    assert len(webhook.stored()) == len(webhook.queued()) == 1


@pytest.mark.parametrize(
    ("kind", "resource"),
    [
        ("payment_method.attached", {"id": "pm_1", "object": "payment_method"}),
        ("balance.available", {"object": "balance"}),
    ],
)
def test_an_event_that_is_not_on_the_list_is_ignored(
    webhook: Webhook, kind: str, resource: dict[str, Any]
) -> None:
    assert webhook.deliver(stripe_event(kind, resource)) == 200
    assert webhook.stored() == []
    assert webhook.queued() == []


def test_nothing_is_queued_when_storing_fails(
    webhook: Webhook, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(webhook.module, "store", Broken())

    assert webhook.deliver(stripe_event()) == 500
    assert webhook.queued() == []


def test_a_retry_finishes_an_event_that_was_stored_but_not_queued(webhook: Webhook) -> None:
    with pytest.MonkeyPatch.context() as broken:
        broken.setattr(webhook.module, "queue", Broken())
        assert webhook.deliver(stripe_event()) == 500
    assert len(webhook.stored()) == 1
    assert webhook.queued() == []

    assert webhook.deliver(stripe_event()) == 200

    assert [row["deliveries"] for row in webhook.stored()] == [2]
    assert len(webhook.queued()) == 1


@pytest.mark.parametrize(
    ("error", "refused", "status"),
    [
        ("ThrottlingException", 3, 200),
        ("ThrottlingException", 4, 500),
        ("TransactionConflictException", 4, 200),
        ("TransactionConflictException", 5, 500),
    ],
)
def test_a_table_that_is_too_busy_is_asked_again(
    webhook: Webhook, monkeypatch: pytest.MonkeyPatch, error: str, refused: int, status: int
) -> None:
    answers = [json.dumps({"__type": error}).encode()] * refused

    def refuse(request: AWSPreparedRequest, **_: object) -> Any:  # noqa: ANN401
        if answers:
            return AWSResponse(request.url, 400, HTTPHeaders(), MockRawResponse(answers.pop()))
        return None

    session = boto3.Session()
    session.events.register_first("before-send.dynamodb.UpdateItem", refuse)
    monkeypatch.setattr(boto3, "DEFAULT_SESSION", session)
    monkeypatch.setattr("botocore.endpoint.time.sleep", lambda _: None)
    webhook.module = load("webhook")

    assert webhook.deliver(stripe_event()) == status

    assert answers == []
    assert len(webhook.queued()) == int(status == 200)


def test_an_unreadable_secret_is_a_500(webhook: Webhook, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET_PARAMETER", "/evergreen/test/missing")

    assert webhook.deliver(stripe_event()) == 500
    assert webhook.stored() == []


def test_a_hundred_deliveries_are_one_event_and_99_counted_repeats(webhook: Webhook) -> None:
    assert {webhook.deliver(stripe_event()) for _ in range(100)} == {200}

    assert [row["deliveries"] for row in webhook.stored()] == [100]
    assert len(webhook.queued()) == 1


def test_a_repeat_does_not_replace_what_was_stored_first(webhook: Webhook) -> None:
    webhook.deliver(stripe_event())
    [first] = webhook.stored()

    webhook.deliver(stripe_event(pending_webhooks=0))

    assert webhook.stored() == [{**first, "deliveries": 2}]


def test_an_event_in_another_api_version_is_kept_with_a_warning(webhook: Webhook) -> None:
    assert webhook.deliver(stripe_event(api_version="2024-06-20")) == 200

    assert [row["api_version"] for row in webhook.stored()] == ["2024-06-20"]
    assert "another API version" in webhook.output.getvalue()


def test_the_log_has_the_event_but_no_secret_or_personal_data(
    webhook: Webhook, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = as_body(stripe_event())
    masked = f"secret=whsec_****{SECRET[-4:]}x"

    webhook.deliver(stripe_event())
    webhook.deliver(stripe_event(livemode=True))
    webhook.post(body, {"stripe-signature": f"{sign(body, secret=OTHER_SECRET)},{masked}"})
    monkeypatch.setattr(webhook.module, "queue", Broken())
    webhook.deliver(stripe_event())

    written = webhook.output.getvalue()
    lines = [json.loads(line) for line in written.splitlines()]
    assert [line["level"] for line in lines] == ["INFO", "WARNING", "WARNING", "ERROR"]
    assert (lines[0]["event_id"], lines[0]["stripe_customer"]) == ("evt_1", CUSTOMER)
    assert lines[0]["correlation_id"] == "request-1"
    assert "event_id" not in lines[1]
    for private in (*PERSONAL, SECRET, SECRET[-4:]):
        assert private not in written
