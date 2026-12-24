import json
import sys
from collections.abc import Iterator, Mapping
from datetime import timedelta
from functools import partial
from operator import add
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import boto3
import certifi
import drill_report
import pytest
import seed_drill
import stripe
import stripe_stand_in
from moto import mock_aws
from saved_customers import NOW, send_receipt
from shoppers import Shopper, everybody
from stripe import HTTPClient, WebhookSignature
from tables import TABLE, Table, create_table

from evergreen.adapters.dynamodb import DynamoEventStore
from evergreen.adapters.stripe_api import API_VERSION, connect
from evergreen.adapters.stripe_billing import StripeBilling
from evergreen.adapters.stripe_events import read_event
from evergreen.adapters.stripe_key import STAND_IN_KEY, stripe_or_stand_in
from evergreen.domain.customers import Customer, Latest, next_state
from evergreen.domain.events import HANDLED_EVENTS, StripeEvent
from evergreen.domain.plans import PRO, TEAM
from evergreen.processor.process import Outcome, process
from evergreen.time_left import TimeLeft

ADDRESS = "https://stand-in.example.com"
DEAD = "evergreen-test-events-dead-letters.fifo"
EVENTS = Path(__file__).parents[2] / "tests/load/events.json"
QUEUE = "evergreen-test-events.fifo"
RUN = int(NOW.timestamp()) // 60
SECRET = "whsec_only_for_tests_3mBd"  # noqa: S105
SENT = {
    "accepted": 15,
    "failed": 1,
    "lost": 0,
    "milliseconds": {"median": 21.4, "p95": 40, "p99": 90, "longest": 1300},
    "rate": 200,
    "requests": 16,
    "seconds": 300,
}


class StandIn(HTTPClient):
    name = "stand-in"

    def __init__(self) -> None:
        super().__init__()
        self.asked: list[str] = []

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str] | None,
        post_data: Any = None,  # noqa: ANN401, ARG002
        **_: object,
    ) -> tuple[str, int, Mapping[str, str]]:
        parts = urlsplit(url)
        self.asked.append(f"{parts.scheme}://{parts.netloc}")
        answer = stripe_stand_in.handler(
            {
                "headers": {name.lower(): value for name, value in (headers or {}).items()},
                "queryStringParameters": dict(parse_qsl(parts.query)),
                "rawPath": parts.path,
                "requestContext": {"http": {"method": method.upper()}},
            },
            None,
        )
        return answer["body"], answer["statusCode"], answer["headers"]


def write(shopper: Shopper) -> Iterator[StripeEvent]:
    for number, event in enumerate(json.loads(EVENTS.read_text())):
        body = (
            json.dumps(event)
            .replace("{{event}}", f"{shopper.code}x{number}")
            .replace("{{shopper}}", shopper.code)
            .replace('"{{now}}"', str(int(NOW.timestamp())))
        )
        signature = WebhookSignature.generate_signature_header(body, SECRET)
        yield read_event(body.encode(), signature, SECRET)


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(stripe_stand_in, "ANSWERS_AFTER_SECONDS", 0)
    monkeypatch.setattr(drill_report, "PAUSE_SECONDS", 0)
    monkeypatch.setattr(drill_report, "RECEIPT_SECONDS", 0)


@pytest.fixture
def billing() -> StripeBilling:
    client = connect(STAND_IN_KEY, StandIn(), ADDRESS)
    return StripeBilling(lambda: client)


@pytest.fixture
def aws() -> Iterator[None]:
    with mock_aws():
        create_table()
        for name in (QUEUE, DEAD):
            boto3.client("sqs").create_queue(QueueName=name, Attributes={"FifoQueue": "true"})
        yield


def run(monkeypatch: pytest.MonkeyPatch, script: Any, *words: str) -> None:  # noqa: ANN401
    monkeypatch.setattr(sys, "argv", [script.__name__, "test", str(RUN), "3", *words])
    script.main()


def apply_everything(billing: StripeBilling) -> None:
    table, store = Table(), DynamoEventStore(boto3.client("dynamodb"), TABLE)
    for shopper in everybody(RUN, 3):
        for number, event in enumerate(write(shopper)):
            moment = NOW + timedelta(seconds=number)
            store.save(event, moment)
            result = process(event.id, table, billing, partial(add, moment, timedelta()))
            assert result.outcome is Outcome.APPLIED
        assert result.change
        send_receipt(table, shopper.id, result.change.latest_invoices[0])


def test_the_app_knows_every_webhook_of_the_load_test() -> None:
    shopper = Shopper(RUN, 7)

    events = list(write(shopper))

    assert len(events) == drill_report.EVENTS_EACH == len({event.id for event in events})
    for event in events:
        assert event.type in HANDLED_EVENTS
        assert (event.group, event.api_version) == (shopper.stripe_id, API_VERSION)


def test_a_made_up_customer_can_be_found_by_its_stripe_id() -> None:
    assert Shopper.of(Shopper(RUN, 7).stripe_id) == Shopper(RUN, 7)
    assert Shopper.of("cus_Tq8vNfzLd2kQxA") is None


def test_the_stand_in_gives_every_customer_the_plan_they_paid_for(billing: StripeBilling) -> None:
    plans = set()
    for shopper in everybody(RUN, 6):
        state = next_state(billing.latest(Customer(shopper.id, shopper.stripe_id)), NOW)

        assert state.subscription
        assert (state.subscription.plan, state.subscription.seats) == (shopper.plan, shopper.seats)
        assert (state.access.plan, state.access.features) == (shopper.plan, shopper.plan.features)
        plans.add(state.access.plan)
    assert plans == {PRO, TEAM}


def test_the_stand_in_has_nothing_for_anybody_else(billing: StripeBilling) -> None:
    latest = billing.latest(Customer("demo-1", "cus_Tq8vNfzLd2kQxA", "clock_Tq8vNfzLd2kQxA"))

    assert latest == Latest(subscriptions=(), entitled=frozenset(), clock=None, invoices=())


@pytest.mark.parametrize(
    ("key", "method", "path", "status"),
    [
        ("sk_test_of_somebody_else", "get", "/v1/invoices", 401),
        (STAND_IN_KEY, "post", "/v1/invoices", 404),
        (STAND_IN_KEY, "get", "/v1/refunds", 404),
    ],
)
def test_the_stand_in_refuses_everything_else(
    key: str, method: str, path: str, status: int
) -> None:
    headers = {"Authorization": f"Bearer {key}"}

    assert StandIn().request(method, f"{ADDRESS}{path}", headers)[1] == status


def test_a_drill_never_asks_the_real_stripe(monkeypatch: pytest.MonkeyPatch) -> None:
    http = StandIn()
    monkeypatch.setattr("stripe.ca_bundle_path", "only for Stripe")
    monkeypatch.setattr("evergreen.adapters.stripe_key.RequestsClient", lambda **_: http)
    settings = {"STRIPE_KEY_PARAMETER": "a/real/key", "STRIPE_STAND_IN_URL": ADDRESS}

    client = stripe_or_stand_in(settings, None, TimeLeft())()  # type: ignore[arg-type]
    client.v1.invoices.list({"customer": Shopper(RUN, 1).stripe_id})

    assert set(http.asked) == {ADDRESS}
    assert stripe.ca_bundle_path == certifi.where()


@pytest.mark.usefixtures("aws")
def test_a_drill_where_nothing_gets_lost(
    billing: StripeBilling,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    run(monkeypatch, seed_drill)
    apply_everything(billing)
    sent = tmp_path / "sent.json"
    sent.write_text(json.dumps(SENT))

    with pytest.raises(SystemExit) as ended:
        run(monkeypatch, drill_report, str(sent))

    assert ended.value.code == 0
    printed = capsys.readouterr().out
    assert "Saved 3 customers in 6 rows of evergreen-test-app." in printed
    assert "300 seconds: 93.75% got a 200, 15 accepted, 15 applied, 100.00% of them" in printed
    assert "| Webhook answered | 21 ms | 40 ms | 90 ms | 1,300 ms |" in printed
    assert "Every customer has the right plan, each event once and one receipt." in printed


@pytest.mark.usefixtures("aws")
def test_a_drill_shows_everything_that_went_wrong(
    billing: StripeBilling,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    run(monkeypatch, seed_drill)
    apply_everything(billing)
    dynamodb, sqs = boto3.client("dynamodb"), boto3.client("sqs")
    first, second, third = everybody(RUN, 3)
    event = {"pk": {"S": f"EVENT#evt_{first.code}x0"}, "sk": {"S": "EVENT"}}
    dynamodb.update_item(TableName=TABLE, Key=event, UpdateExpression="REMOVE done_at")
    for row in dynamodb.scan(TableName=TABLE)["Items"]:
        gone = row["pk"]["S"] == f"CUSTOMER#{second.id}" and row["sk"]["S"].startswith("TIMELINE#")
        if gone or row["pk"]["S"] == f"CUSTOMER#{third.id}":
            dynamodb.delete_item(TableName=TABLE, Key={"pk": row["pk"], "sk": row["sk"]})
    url = sqs.get_queue_url(QueueName=DEAD)["QueueUrl"]
    message: Any = {"MessageGroupId": "a", "MessageDeduplicationId": "a"}
    sqs.send_message(QueueUrl=url, MessageBody="{}", **message)
    sent = tmp_path / "sent.json"
    sent.write_text(json.dumps(SENT | {"accepted": 17, "lost": 1}))

    with pytest.raises(SystemExit) as ended:
        run(monkeypatch, drill_report, str(sent))

    assert ended.value.code == 1
    assert capsys.readouterr().out.strip().splitlines()[-7:] == [
        "- 1 webhooks weren't accepted",
        "- 2 accepted events are missing",
        "- 1 events weren't applied",
        "- 1 messages are in the dead-letter queue",
        "- 1 customers don't have the plan they paid for",
        "- 2 customers have an event twice or not at all",
        "- 1 customers didn't get exactly one receipt",
    ]


@pytest.mark.usefixtures("aws")
def test_the_report_waits_for_a_receipt_that_is_tried_again(
    billing: StripeBilling, monkeypatch: pytest.MonkeyPatch
) -> None:
    run(monkeypatch, seed_drill)
    apply_everything(billing)
    dynamodb = boto3.client("dynamodb")
    rows = dynamodb.scan(TableName=TABLE)["Items"]
    late = next(row for row in rows if row["sk"]["S"].startswith("INBOX#"))
    dynamodb.delete_item(TableName=TABLE, Key={"pk": late["pk"], "sk": late["sk"]})
    monkeypatch.setattr(drill_report, "RECEIPT_SECONDS", 60)
    monkeypatch.setattr(
        drill_report, "sleep", lambda _: dynamodb.put_item(TableName=TABLE, Item=late)
    )

    found = drill_report.read_when_receipts_are_there(dynamodb, TABLE, RUN, 3)

    assert found.receipts.total() == 3


@pytest.mark.usefixtures("aws")
def test_the_report_waits_until_the_queue_is_empty() -> None:
    sqs = boto3.client("sqs")
    url = sqs.get_queue_url(QueueName=QUEUE)["QueueUrl"]
    message: Any = {"MessageGroupId": "a", "MessageDeduplicationId": "a"}
    sqs.send_message(QueueUrl=url, MessageBody="{}", **message)

    assert drill_report.wait_until_empty(sqs, QUEUE, minutes=0.001) > 0
    sqs.purge_queue(QueueUrl=url)
    assert drill_report.wait_until_empty(sqs, QUEUE, minutes=1) == 0
