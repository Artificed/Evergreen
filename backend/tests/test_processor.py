import json
import os
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import timedelta
from io import StringIO
from types import ModuleType
from typing import Any
from unittest.mock import Mock

import boto3
import pytest
import stripe
from aws_lambda_powertools.utilities.parameters import SSMProvider
from aws_lambda_powertools.utilities.parameters.exceptions import GetParameterError
from botocore.exceptions import ClientError, EndpointConnectionError, ReadTimeoutError
from lambda_tools import context, from_queue, load, remove, take
from moto import mock_aws
from simulated_stripe import CLOCK, CUSTOMER, SimulatedStripe, subscribed
from stripe_payloads import PERSONAL
from tables import TABLE, Table, create_table, read_rows

from evergreen.adapters.aws import read_secret
from evergreen.adapters.billing_table import MissingEventError
from evergreen.adapters.sqs import NotSentError, SqsEventQueue
from evergreen.adapters.stripe_client import (
    SECONDS_TO_SAVE,
    NotASandboxKeyError,
    StripeBusyError,
    StripeDownError,
    StripeFailedError,
)
from evergreen.domain.changes import OldVersionError, StoredEvent
from evergreen.domain.customers import Customer, Latest
from evergreen.domain.experiments import Experiment, ExperimentKind, Part, PastEvent
from evergreen.domain.plans import FREE, PRO
from evergreen.time_left import OutOfTimeError

KEY = "rk_test_only_for_tests_7xQz"
KEY_NAME = "/evergreen/test/stripe/processor-key"
MAX_TRIES = 8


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

    def run(self, start: Callable[[], Any] = context) -> int:
        rounds = 0
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(self.module, "FIRST_WAIT_SECONDS", 0)
            while messages := take(self.queue):
                rounds += 1
                answer = self.module.handler(from_queue(messages), start())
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
        found = self.table.by_stripe_id(CUSTOMER, self.stripe.clock())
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
    monkeypatch.setenv("MAX_TRIES", str(MAX_TRIES))
    with mock_aws():
        create_table()
        save_key(KEY)
        dead = create_queue("dead")
        arn = boto3.client("sqs").get_queue_attributes(QueueUrl=dead, AttributeNames=["QueueArn"])
        redrive = {
            "maxReceiveCount": MAX_TRIES,
            "deadLetterTargetArn": arn["Attributes"]["QueueArn"],
        }
        queue = create_queue("events", RedrivePolicy=json.dumps(redrive))
        monkeypatch.setenv("QUEUE_URL", queue)
        monkeypatch.setenv("DEAD_LETTERS_URL", dead)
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
        raise StripeDownError("APIConnectionError")

    customer_of_charge = latest


class SlowStripe:
    def __init__(self, seconds: float) -> None:
        self.seconds = seconds
        self.left = 0.0
        self.ended_with: list[float] = []

    def start(self, seconds_left: float = 30) -> Any:  # noqa: ANN401
        self.left = seconds_left
        started = context()
        started.get_remaining_time_in_millis = lambda: round(self.left * 1000)
        return started

    def wait(self) -> None:
        self.left -= self.seconds
        self.ended_with.append(self.left)

    def answer(
        self, _: object, _method: str, url: str, *__: object
    ) -> tuple[bytes, int, dict[str, str]]:
        self.wait()
        clock = {"id": CLOCK, "object": "test_helpers.test_clock", "frozen_time": 1797928049}
        nothing = {"object": "list", "url": "/v1", "has_more": False, "data": []}
        return json.dumps(clock if "test_clocks" in url else nothing).encode(), 200, {}

    def hang(self, *_: object) -> None:
        self.wait()
        raise stripe.APIConnectionError("Read timed out", should_retry=True)  # type: ignore[no-untyped-call]


class Refusing:
    def latest(self, _customer: Customer) -> Latest:
        raise StripeFailedError("PermissionError 403")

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


def test_an_event_waits_until_stripe_is_back(
    processor: Processor, monkeypatch: pytest.MonkeyPatch
) -> None:
    event = processor.stripe.events[0]
    processor.send(event)
    [message] = take(processor.queue)
    with monkeypatch.context() as patch:
        patch.setattr(processor.module, "billing", Down())
        for tries in range(1, MAX_TRIES):
            message["Attributes"]["ApproximateReceiveCount"] = str(tries)
            answer = processor.module.handler(from_queue([message]), context())
            assert answer == {"batchItemFailures": [{"itemIdentifier": message["MessageId"]}]}
    message["Attributes"]["ApproximateReceiveCount"] = str(MAX_TRIES)

    assert processor.module.handler(from_queue([message]), context()) == {"batchItemFailures": []}

    assert processor.customer.version == 1
    assert take(processor.dead) == []
    assert "listed_in" not in row_of(event)
    assert [line["level"] for line in processor.log] == ["WARNING"] * (MAX_TRIES - 1) + ["INFO"]


def test_events_that_waited_too_long_finish_after_they_are_sent_back(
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


@pytest.mark.parametrize(
    ("billing", "expected"),
    [(Down(), [10, 20, 40, 80, 160, 300, 300]), (Refusing(), [10, 20, 40, 80])],
)
def test_the_waits_grow_until_the_event_is_given_up(
    processor: Processor, monkeypatch: pytest.MonkeyPatch, billing: object, expected: list[int]
) -> None:
    waits: list[int] = []
    processor.module.queue._client.meta.events.register(  # noqa: SLF001
        "provide-client-params.sqs.ChangeMessageVisibility",
        lambda params, **_: waits.append(params["VisibilityTimeout"]),
    )
    monkeypatch.setattr(processor.module, "billing", billing)
    processor.send(processor.stripe.events[0])
    [message] = take(processor.queue)

    for tries in range(1, len(expected) + 1):
        message["Attributes"]["ApproximateReceiveCount"] = str(tries)
        processor.module.handler(from_queue([message]), context())
        assert take(processor.dead) == []
    message["Attributes"]["ApproximateReceiveCount"] = str(len(expected) + 1)
    answer = processor.module.handler(from_queue([message]), context())

    [given_up] = take(processor.dead)
    assert waits == expected
    assert answer == {"batchItemFailures": []}
    assert given_up["Body"] == message["Body"]
    assert given_up["Attributes"]["MessageGroupId"] == CUSTOMER


def test_an_event_stays_queued_when_the_dead_letter_queue_is_down(
    processor: Processor, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(**_: object) -> None:
        raise EndpointConnectionError(endpoint_url="https://sqs.us-east-1.amazonaws.com")

    monkeypatch.setattr(processor.module, "billing", Refusing())
    monkeypatch.setattr(processor.module.dead_letters._client, "send_message", refuse)  # noqa: SLF001
    processor.send(processor.stripe.events[0])
    [message] = take(processor.queue)
    message["Attributes"]["ApproximateReceiveCount"] = "5"

    answer = processor.module.handler(from_queue([message]), context())

    assert answer == {"batchItemFailures": [{"itemIdentifier": message["MessageId"]}]}


def refused_by_aws(code: str, *reasons: str, status: int = 400) -> ClientError:
    answer: Any = {
        "Error": {"Code": code, "Message": "No"},
        "ResponseMetadata": {"HTTPStatusCode": status},
        "CancellationReasons": [{"Code": reason} for reason in reasons],
    }
    return ClientError(answer, "TransactWriteItems")


def without_a_key(cause: Exception) -> Exception:
    client = Mock(get_parameter=Mock(side_effect=cause))
    with pytest.raises(GetParameterError) as raised:
        read_secret(SSMProvider(boto3_client=client), KEY_NAME)
    return raised.value


SLOW_DOWN = refused_by_aws("ThrottlingException")
CANCELED = "TransactionCanceledException"


@pytest.mark.parametrize(
    ("error", "tries"),
    [
        (StripeDownError(), MAX_TRIES),
        (StripeBusyError(), MAX_TRIES),
        (OldVersionError(), MAX_TRIES),
        (EndpointConnectionError(endpoint_url="https://dynamodb"), MAX_TRIES),
        (ReadTimeoutError(endpoint_url="https://dynamodb"), MAX_TRIES),
        (SLOW_DOWN, MAX_TRIES),
        (refused_by_aws(CANCELED, "None", "ThrottlingError"), MAX_TRIES),
        (refused_by_aws("InternalServerError", status=500), MAX_TRIES),
        (without_a_key(SLOW_DOWN), MAX_TRIES),
        (without_a_key(EndpointConnectionError(endpoint_url="https://ssm")), MAX_TRIES),
        (refused_by_aws(CANCELED, "ValidationError"), 5),
        (without_a_key(refused_by_aws("AccessDeniedException")), 5),
        (StripeFailedError(), 5),
        (MissingEventError(), 5),
        (KeyError("status"), 5),
    ],
    ids=lambda each: type(each).__name__,
)
def test_only_errors_that_pass_by_themselves_get_many_tries(
    processor: Processor, error: Exception, tries: int
) -> None:
    assert processor.module.max_tries(error) == tries


def row_of(event: StoredEvent) -> dict[str, Any]:
    [row] = [row for row in read_rows() if row["pk"] == f"EVENT#{event.id}"]
    return row


def test_an_event_that_is_given_up_is_listed_until_it_works(
    processor: Processor, monkeypatch: pytest.MonkeyPatch
) -> None:
    event, *_ = processor.stripe.events
    with monkeypatch.context() as patch:
        patch.setattr(processor.module, "billing", Refusing())
        processor.send(event)
        processor.run()

    row, now = row_of(event), processor.stripe.clock().isoformat(timespec="microseconds")
    assert (row["listed_in"], row["listed_by"]) == ("FAILED_EVENTS", f"{now}#{event.id}")
    assert (row["failed_with"], row["tries"]) == ("StripeFailedError", 5)

    processor.send_back()
    processor.run()

    row = row_of(event)
    assert row.keys() & {"listed_in", "listed_by"} == set()
    assert (row["outcome"], row["failed_with"]) == ("applied", "StripeFailedError")


def test_the_log_says_when_an_event_is_given_up(
    processor: Processor, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(processor.module, "billing", Refusing())
    processor.send(processor.stripe.events[0])

    processor.run()

    assert [(line["tries"], line["given_up"]) for line in processor.log] == [
        (1, False),
        (2, False),
        (3, False),
        (4, False),
        (5, True),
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


def test_an_event_is_given_up_even_when_its_note_is_not_saved(
    processor: Processor, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(**_: object) -> None:
        raise EndpointConnectionError(endpoint_url="https://dynamodb.us-east-1.amazonaws.com")

    monkeypatch.setattr(processor.module, "billing", Refusing())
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
    monkeypatch.setattr(processor.module, "billing", Refusing())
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


def test_events_that_are_sent_again_keep_their_order(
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

    assert processor.run(lambda: context(seconds_left=14)) == MAX_TRIES

    assert processor.customer.version == 0
    assert {line["exception_name"] for line in processor.log} == {"OutOfTimeError"}
    assert [line["level"] for line in processor.log] == ["WARNING"] * (MAX_TRIES - 1) + ["ERROR"]


@pytest.mark.parametrize("seconds", [0.2, 3.7, 4, 6.9])
def test_a_slow_stripe_never_makes_a_run_too_long(
    processor: Processor, monkeypatch: pytest.MonkeyPatch, seconds: float
) -> None:
    slow, module = SlowStripe(seconds), processor.module
    monkeypatch.setattr(module, "billing", module.StripeBilling(module.stripe_client))
    monkeypatch.setattr(stripe.RequestsClient, "request", slow.answer)
    events = processor.stripe.events
    processor.send(*events)

    processor.run(slow.start)

    assert min(slow.ended_with) >= SECONDS_TO_SAVE
    assert processor.customer.version == len(events)
    errors = {line["exception_name"] for line in processor.log if "exception_name" in line}
    assert errors <= {"OutOfTimeError"}


def test_a_request_is_only_repeated_when_there_is_time_for_it(
    processor: Processor, monkeypatch: pytest.MonkeyPatch
) -> None:
    slow = SlowStripe(seconds=5)
    monkeypatch.setattr(stripe.RequestsClient, "request", slow.hang)
    processor.module.time_left.follow(slow.start(seconds_left=13))

    with pytest.raises(OutOfTimeError):
        processor.module.stripe_client().v1.charges.retrieve("ch_1")

    assert slow.ended_with == [8]


@pytest.mark.usefixtures("dead")
@pytest.mark.parametrize("key", ["rk_live_1", "sk_live_1", "a placeholder"])
def test_the_processor_refuses_to_start_without_a_sandbox_key(key: str) -> None:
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
