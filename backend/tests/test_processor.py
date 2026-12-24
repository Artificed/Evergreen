import importlib
import json
import os
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from io import StringIO
from types import ModuleType
from typing import Any
from unittest.mock import Mock

import boto3
import pytest
import stripe
from botocore.exceptions import EndpointConnectionError
from lambda_tools import context, from_queue, load, remove, take
from moto import mock_aws
from simulated_stripe import CLOCK, CUSTOMER, SimulatedStripe, subscribed
from stripe_payloads import PERSONAL
from tables import TABLE, Table, create_table, read_rows

from evergreen.adapters.billing_table import MissingEventError
from evergreen.adapters.sqs import NotSentError, SqsEventQueue
from evergreen.adapters.stripe_api import NotASandboxKeyError
from evergreen.adapters.stripe_errors import StripeFailedError
from evergreen.domain.changes import StoredEvent
from evergreen.domain.customers import Customer, Latest
from evergreen.domain.experiments import Experiment, ExperimentKind, Part, PastEvent
from evergreen.domain.plans import FREE, PRO

KEY = "rk_test_only_for_tests_7xQz"
KEY_NAME = "/evergreen/test/stripe/processor-key"
MOST_TRIES = 3


def create_queue(name: str, **attributes: str) -> str:
    attributes |= {"FifoQueue": "true", "VisibilityTimeout": "0"}
    created = boto3.client("sqs").create_queue(
        QueueName=f"evergreen-test-{name}.fifo",
        Attributes=attributes,  # type: ignore[arg-type]
    )
    return created["QueueUrl"]


class Processor:
    def __init__(self, module: ModuleType, output: StringIO, dead: str) -> None:
        self.module = module
        self.output = output
        self.table = Table()
        self.stripe = subscribed()
        self.table.register(Customer("customer-1", CUSTOMER, CLOCK), self.stripe.clock())
        self.sqs = boto3.client("sqs")
        self.dead = dead
        self.queue = os.environ["QUEUE_URL"]

    def send(self, *events: StoredEvent, times: int = 1) -> None:
        self.table.receive(events)
        for event in events:
            for number in range(times):
                self.sqs.send_message(
                    QueueUrl=self.queue,
                    MessageBody=json.dumps({"event_id": event.id, "type": event.type}),
                    MessageGroupId=event.group,
                    MessageDeduplicationId=f"{event.id}-{number}",
                )

    def run(self, seconds_left: int = 30) -> int:
        rounds = 0
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(self.module, "FIRST_RETRY_SECONDS", 0)
            while messages := take(self.queue):
                rounds += 1
                answer = self.module.handler(from_queue(messages), context(seconds_left))
                failed = {item["itemIdentifier"] for item in answer["batchItemFailures"]}
                for message in messages:
                    if message["MessageId"] not in failed:
                        remove(self.queue, message)
        return rounds

    def send_back(self) -> int:
        messages = take(self.dead)
        for message in messages:
            self.sqs.send_message(
                QueueUrl=self.queue,
                MessageBody=message["Body"],
                MessageGroupId=message["Attributes"]["MessageGroupId"],
                MessageDeduplicationId=message["MessageId"],
            )
            remove(self.dead, message)
        return len(messages)

    @property
    def customer(self) -> Customer:
        found = self.table.customer(CUSTOMER, self.stripe.clock())
        assert found
        return found

    @property
    def log(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.output.getvalue().splitlines()]

    def start(self, kind: ExperimentKind, sent: int) -> None:
        experiment = Experiment("experiment-1", kind, self.stripe.clock(), sent)
        self.table.save_experiment(self.customer, experiment)


def save_key(key: str) -> None:
    boto3.client("ssm").put_parameter(Name=KEY_NAME, Value=key, Type="SecureString", Overwrite=True)


@pytest.fixture
def dead(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    monkeypatch.setenv("TABLE_NAME", TABLE)
    monkeypatch.setenv("STRIPE_KEY_PARAMETER", KEY_NAME)
    monkeypatch.setenv("MOST_TRIES", str(MOST_TRIES))
    with mock_aws():
        create_table()
        save_key(KEY)
        dead = create_queue("dead")
        arn = boto3.client("sqs").get_queue_attributes(QueueUrl=dead, AttributeNames=["QueueArn"])
        redrive = {
            "maxReceiveCount": MOST_TRIES,
            "deadLetterTargetArn": arn["Attributes"]["QueueArn"],
        }
        queue = create_queue("events", RedrivePolicy=json.dumps(redrive))
        monkeypatch.setenv("QUEUE_URL", queue)
        yield dead


@pytest.fixture
def processor(dead: str, monkeypatch: pytest.MonkeyPatch) -> Processor:
    module = load("processor")
    output = StringIO()
    for handler in module.logger.handlers:
        monkeypatch.setattr(handler, "stream", output)
    processor = Processor(module, output, dead)
    monkeypatch.setattr(module, "billing", processor.stripe)
    monkeypatch.setattr(module, "now", processor.stripe.clock)
    return processor


class Down:
    def latest(self, _customer: Customer) -> Latest:
        raise StripeFailedError("APIConnectionError")

    customer_of_charge = latest


def test_events_from_the_queue_change_the_access(processor: Processor) -> None:
    processor.send(*processor.stripe.events)

    processor.run()

    assert processor.customer.state.access.plan is PRO
    assert processor.customer.state.access.features == PRO.features
    assert processor.customer.version == len(processor.stripe.events)
    assert take(processor.queue) == []


def test_a_repeat_is_skipped_and_counted(processor: Processor) -> None:
    created = processor.stripe.events[0]
    processor.send(created, times=100)

    processor.run()

    [row] = [row for row in read_rows() if row["pk"] == f"EVENT#{created.id}"]
    assert row["repeats"] == 99
    assert processor.customer.version == 1
    assert len(processor.table.outbox) == 1


def test_events_wait_while_stripe_is_down_and_finish_after_they_are_sent_back(
    processor: Processor, monkeypatch: pytest.MonkeyPatch
) -> None:
    processor.stripe.cancel()
    processor.stripe.catch_up()
    events = processor.stripe.events
    with monkeypatch.context() as patch:
        patch.setattr(processor.module, "billing", Down())
        processor.send(*events)
        processor.run()
        assert processor.customer.version == 0

    assert processor.send_back() == len(events)
    processor.run()

    assert processor.customer.version == len(events)
    assert processor.customer.state.access.plan is FREE
    assert processor.send_back() == 0


def test_one_customer_who_fails_does_not_hold_up_the_others(
    processor: Processor, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = SimulatedStripe(on_a_test_clock=False)
    other.send("customer.updated", group="cus_2")
    other.send("customer.updated", group="cus_2")
    broken = [replace(event, id=f"evt_other_{number}") for number, event in enumerate(other.events)]
    processor.table.register(Customer("customer-2", "cus_2"), processor.stripe.clock())
    latest = processor.stripe.latest

    def fail_for_the_other(customer: Customer) -> Latest:
        if customer.id == "customer-2":
            raise StripeFailedError("APIError 500")
        return latest(customer)

    monkeypatch.setattr(processor.stripe, "latest", fail_for_the_other)
    processor.send(broken[0], processor.stripe.events[0], broken[1], processor.stripe.events[1])

    event = from_queue(take(processor.queue))
    answer = processor.module.handler(event, context())

    messages = {record["messageId"]: json.loads(record["body"]) for record in event["Records"]}
    failed = [messages[item["itemIdentifier"]]["event_id"] for item in answer["batchItemFailures"]]
    done = {message["event_id"] for message in messages.values()} - set(failed)
    assert set(failed) == {event_id for event_id in failed if event_id.startswith("evt_other")}
    assert failed
    assert done
    assert processor.customer.version == len(done)


def test_only_the_event_that_failed_goes_back_to_the_queue(
    processor: Processor, monkeypatch: pytest.MonkeyPatch
) -> None:
    events = processor.stripe.events
    broken, *others = events
    read_event = processor.module.store.event

    def lose_the_first(event_id: str) -> StoredEvent:
        if event_id == broken.id:
            raise MissingEventError(event_id)
        event: StoredEvent = read_event(event_id)
        return event

    monkeypatch.setattr(processor.module.store, "event", lose_the_first)
    processor.table.receive(events)
    batch = from_queue(
        {
            "MessageId": event.id,
            "ReceiptHandle": event.id,
            "Body": json.dumps({"event_id": event.id, "type": event.type}),
            "Attributes": {"MessageGroupId": CUSTOMER, "ApproximateReceiveCount": "1"},
        }
        for event in events
    )

    answer = processor.module.handler(batch, context())

    assert answer == {"batchItemFailures": [{"itemIdentifier": broken.id}]}
    assert processor.customer.version == len(others)
    assert processor.customer.state.access.plan is PRO


def test_an_event_comes_back_after_ten_seconds_and_gives_up_right_after_its_last_try(
    processor: Processor, monkeypatch: pytest.MonkeyPatch
) -> None:
    waits: list[int] = []
    processor.module.queue._client.meta.events.register(  # noqa: SLF001
        "provide-client-params.sqs.ChangeMessageVisibility",
        lambda params, **_: waits.append(params["VisibilityTimeout"]),
    )
    monkeypatch.setattr(processor.module, "billing", Down())
    processor.send(processor.stripe.events[0])
    [message] = take(processor.queue)

    for tries in ("1", "2", "3"):
        message["Attributes"]["ApproximateReceiveCount"] = tries
        processor.module.handler(from_queue([message]), context())

    assert waits == [10, 0]


def row_of(event: StoredEvent) -> dict[str, Any]:
    [row] = [row for row in read_rows() if row["pk"] == f"EVENT#{event.id}"]
    return row


def test_an_event_that_failed_three_times_is_listed_until_it_works(
    processor: Processor, monkeypatch: pytest.MonkeyPatch
) -> None:
    event, *_ = processor.stripe.events
    with monkeypatch.context() as patch:
        patch.setattr(processor.module, "billing", Down())
        processor.send(event)
        processor.run()

    row, now = row_of(event), processor.stripe.clock().isoformat(timespec="microseconds")
    assert (row["listed_in"], row["listed_by"]) == ("FAILED_EVENTS", f"customer-1#{now}#{event.id}")
    assert (row["failed_with"], row["tries"]) == ("StripeFailedError", 3)

    processor.send_back()
    processor.run()

    row = row_of(event)
    assert row.keys() & {"listed_in", "listed_by"} == set()
    assert (row["outcome"], row["failed_with"]) == ("applied", "StripeFailedError")


def test_the_log_says_when_an_event_is_given_up(
    processor: Processor, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(processor.module, "billing", Down())
    processor.send(processor.stripe.events[0])
    [message] = take(processor.queue)

    for tries in range(1, MOST_TRIES + 1):
        message["Attributes"]["ApproximateReceiveCount"] = str(tries)
        processor.module.handler(from_queue([message]), context())

    assert [(line["tries"], line["given_up"]) for line in processor.log] == [
        (1, False),
        (2, False),
        (3, True),
    ]


def test_the_log_names_the_customer_only_when_the_event_is_about_one(processor: Processor) -> None:
    processor.stripe.send("test_helpers.test_clock.ready", group=CLOCK)
    created, *_, ready = processor.stripe.events
    processor.send(created, ready)
    processor.run()

    named = {line["event_id"]: line.get("stripe_customer") for line in processor.log}
    assert named == {created.id: CUSTOMER, ready.id: None}


def test_a_repeat_that_fails_is_not_listed(
    processor: Processor, monkeypatch: pytest.MonkeyPatch
) -> None:
    event, *_ = processor.stripe.events
    processor.send(event)
    processor.run()

    def refuse(_event: StoredEvent) -> None:
        raise StripeFailedError("APIConnectionError")

    monkeypatch.setattr(processor.module.store, "count_repeat", refuse)
    processor.send(event)
    processor.run()

    assert len(take(processor.dead)) == 1
    assert "listed_in" not in row_of(event)


def test_the_timeline_says_how_many_tries_an_event_needed(processor: Processor) -> None:
    created = processor.stripe.events[0]
    processor.send(created)
    [message] = take(processor.queue)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(processor.module, "billing", Down())
        processor.module.handler(from_queue([message]), context())
    message["Attributes"]["ApproximateReceiveCount"] = "2"

    processor.module.handler(from_queue([message]), context())

    [entry] = processor.table.timeline
    assert (entry["id"], entry["tries"]) == (created.id, 2)


def test_an_event_reaches_the_dead_letter_queue_even_when_the_note_is_not_saved(
    processor: Processor, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(**_: object) -> None:
        raise EndpointConnectionError(endpoint_url="https://dynamodb.us-east-1.amazonaws.com")

    monkeypatch.setattr(processor.module, "billing", Down())
    monkeypatch.setattr(processor.module.failures._client, "update_item", refuse)  # noqa: SLF001
    processor.send(processor.stripe.events[0])

    processor.run()

    assert len(take(processor.dead)) == 1
    assert processor.log[-1]["message"] == "Could not note why an event failed"


def test_a_failed_event_comes_back_even_when_its_wait_stays_long(
    processor: Processor, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(**_: object) -> None:
        raise EndpointConnectionError(endpoint_url="https://sqs.us-east-1.amazonaws.com")

    monkeypatch.setattr(processor.module.queue._client, "change_message_visibility", refuse)  # noqa: SLF001
    monkeypatch.setattr(processor.module, "billing", Down())
    processor.send(processor.stripe.events[0])

    [message] = take(processor.queue)
    answer = processor.module.handler(from_queue([message]), context())

    assert answer == {"batchItemFailures": [{"itemIdentifier": message["MessageId"]}]}
    assert [line["level"] for line in processor.log] == ["ERROR", "WARNING"]


def parts(events: list[StoredEvent]) -> list[tuple[PastEvent, Part]]:
    return [
        (
            PastEvent(event.id, event.type),
            Part("customer-1", "experiment-1", number, again=True),
        )
        for number, event in enumerate(events, start=1)
    ]


def test_events_that_are_sent_again_arrive_one_by_one_in_the_order_they_were_sent(
    processor: Processor,
) -> None:
    created, *others = processor.stripe.events
    processor.send(created, *others)
    processor.run()
    again = [*others, created] * 4
    processor.start(ExperimentKind.SHUFFLE, sent=len(again))

    processor.module.queue.send_parts(CUSTOMER, parts(again))
    processor.run()

    assert processor.customer.experiment
    assert processor.customer.experiment.handled == len(again) == 12
    lines = processor.log[-len(again) :]
    assert [(line["event_id"], line["outcome"]) for line in lines] == [
        (event.id, "applied") for event in again
    ]
    assert not any("seconds" in line for line in lines)


def test_an_event_that_the_queue_did_not_take_is_an_error(processor: Processor) -> None:
    client = Mock()
    client.send_message_batch.return_value = {"Failed": [{"Id": "2", "Code": "InternalError"}]}

    with pytest.raises(NotSentError, match="InternalError"):
        SqsEventQueue(client, "").send_parts(CUSTOMER, parts(processor.stripe.events))


def test_a_crash_on_purpose_takes_one_more_try(processor: Processor) -> None:
    processor.start(ExperimentKind.CRASH, sent=1)
    processor.send(processor.stripe.events[0])

    assert processor.run() == 2

    assert [(line["message"], line["level"], line["tries"]) for line in processor.log] == [
        ("Crashed on purpose", "WARNING", 1),
        ("Handled an event", "INFO", 2),
    ]
    assert processor.customer.experiment
    assert processor.customer.experiment.handled == 1


def test_an_event_without_enough_time_goes_back_to_the_queue(processor: Processor) -> None:
    processor.send(processor.stripe.events[0])

    assert processor.run(seconds_left=14) == 3

    assert processor.customer.version == 0
    assert {line["exception_name"] for line in processor.log} == {"OutOfTimeError"}
    assert [line["level"] for line in processor.log] == ["WARNING", "WARNING", "ERROR"]


@pytest.mark.usefixtures("dead")
@pytest.mark.parametrize("key", ["rk_live_1", "sk_live_1", "a placeholder"])
def test_it_refuses_to_start_without_a_sandbox_key(key: str) -> None:
    save_key(key)

    with pytest.raises(NotASandboxKeyError) as error:
        load("processor")
    assert key not in str(error.value)


@pytest.mark.usefixtures("dead")
def test_a_new_key_is_used_when_the_old_one_is_five_minutes_old() -> None:
    module = load("processor")
    first = module.stripe_client()
    save_key("rk_test_the_next_one")
    assert module.stripe_client() is first

    for name, (value, expires) in list(module.parameters.store.items()):
        module.parameters.store[name] = module.parameters.store[name].__class__(
            value, expires - timedelta(seconds=300)
        )

    assert module.stripe_client() is not first


def test_the_log_says_what_happened_without_keys_or_personal_data(
    processor: Processor, monkeypatch: pytest.MonkeyPatch
) -> None:
    created, *_ = processor.stripe.events
    processor.send(created, times=2)
    processor.run()
    first, second = processor.log
    assert first["message"] == second["message"] == "Handled an event"
    assert (first["event_id"], first["event_type"]) == (created.id, created.type)
    assert (first["outcome"], first["customer_id"], first["version"]) == (
        "applied",
        "customer-1",
        1,
    )
    assert first["stripe_customer"] == CUSTOMER
    assert "subscription.status" in first["changed"]
    assert first["seconds"] == 0
    assert second["outcome"] == "repeat"

    def refuse(*_: object, **__: object) -> None:
        raise stripe.AuthenticationError(
            f"Invalid API Key provided: rk_test_****{KEY[-4:]} of {PERSONAL[0]}", http_status=401
        )

    monkeypatch.setattr(
        processor.module, "billing", processor.module.StripeBilling(processor.module.stripe_client)
    )
    monkeypatch.setattr(stripe.StripeClient, "raw_request", refuse)
    monkeypatch.setattr(stripe.RequestsClient, "request", refuse)
    processor.send(processor.stripe.events[1])
    processor.run()

    written = processor.output.getvalue()
    assert "AuthenticationError 401" in written
    for private in (*PERSONAL, KEY, KEY[-4:]):
        assert private not in written


def test_the_clock_is_the_real_time(processor: Processor) -> None:
    module = importlib.reload(processor.module)

    assert abs(module.now() - datetime.now(UTC)) < timedelta(seconds=5)
