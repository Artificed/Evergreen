import importlib
import json
import sys
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from io import StringIO
from types import ModuleType, SimpleNamespace
from typing import Any

import boto3
import pytest
import stripe
from aws_lambda_powertools.utilities.batch.exceptions import BatchProcessingError
from moto import mock_aws
from simulated_stripe import CLOCK, CUSTOMER, SimulatedStripe, subscribed
from stripe_payloads import PERSONAL
from tables import TABLE, Table, create_table, read_rows

from evergreen.adapters.stripe_api import NotASandboxKeyError
from evergreen.adapters.stripe_billing import StripeFailedError
from evergreen.domain.changes import StoredEvent
from evergreen.domain.customers import Customer, Latest
from evergreen.domain.plans import FREE, PRO

KEY = "rk_test_only_for_tests_7xQz"
KEY_NAME = "/evergreen/test/stripe/processor-key"
EMPTY_ANSWERS = 5
ARN = "arn:aws:lambda:us-east-1:123456789012:function:evergreen-test-processor"


def context(seconds_left: int = 30) -> Any:  # noqa: ANN401
    return SimpleNamespace(
        function_name="evergreen-test-processor",
        memory_limit_in_mb=1024,
        invoked_function_arn=ARN,
        aws_request_id="11111111-2222-3333-4444-555555555555",
        get_remaining_time_in_millis=lambda: seconds_left * 1000,
    )


def as_record(message: Any) -> dict[str, Any]:  # noqa: ANN401
    return {
        "messageId": message["MessageId"],
        "receiptHandle": message["ReceiptHandle"],
        "body": message["Body"],
        "attributes": message["Attributes"],
        "messageAttributes": {},
        "eventSource": "aws:sqs",
        "eventSourceARN": "arn:aws:sqs:us-east-1:123456789012:evergreen-test-events.fifo",
        "awsRegion": "us-east-1",
    }


class Processor:
    def __init__(self, module: ModuleType, output: StringIO) -> None:
        self.module = module
        self.output = output
        self.table = Table()
        self.stripe = subscribed()
        self.table.register(Customer("customer-1", CUSTOMER, CLOCK), self.stripe.clock())
        self.sqs = boto3.client("sqs")
        self.dead = self._create_queue("dead")
        arn = self.sqs.get_queue_attributes(QueueUrl=self.dead, AttributeNames=["QueueArn"])
        redrive = {"maxReceiveCount": 3, "deadLetterTargetArn": arn["Attributes"]["QueueArn"]}
        self.queue = self._create_queue("events", RedrivePolicy=json.dumps(redrive))

    def _create_queue(self, name: str, **attributes: str) -> str:
        attributes |= {"FifoQueue": "true", "VisibilityTimeout": "0"}
        created = self.sqs.create_queue(
            QueueName=f"evergreen-test-{name}.fifo",
            Attributes=attributes,  # type: ignore[arg-type]
        )
        return created["QueueUrl"]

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

    def receive(self, queue: str) -> list[Any]:
        for _ in range(EMPTY_ANSWERS):
            answer = self.sqs.receive_message(
                QueueUrl=queue, MaxNumberOfMessages=5, MessageSystemAttributeNames=["All"]
            )
            if "Messages" in answer:
                return answer["Messages"]
        return []

    def run(self, seconds_left: int = 30) -> int:
        rounds = 0
        while messages := self.receive(self.queue):
            rounds += 1
            event = {"Records": [as_record(message) for message in messages]}
            try:
                answer = self.module.handler(event, context(seconds_left))
                failed = {item["itemIdentifier"] for item in answer["batchItemFailures"]}
            except BatchProcessingError:
                failed = {message["MessageId"] for message in messages}
            for message in messages:
                if message["MessageId"] not in failed:
                    self.sqs.delete_message(
                        QueueUrl=self.queue, ReceiptHandle=message["ReceiptHandle"]
                    )
        return rounds

    def send_back(self) -> int:
        messages = self.receive(self.dead)
        for message in messages:
            self.sqs.send_message(
                QueueUrl=self.queue,
                MessageBody=message["Body"],
                MessageGroupId=message["Attributes"]["MessageGroupId"],
                MessageDeduplicationId=message["MessageId"],
            )
            self.sqs.delete_message(QueueUrl=self.dead, ReceiptHandle=message["ReceiptHandle"])
        return len(messages)

    @property
    def customer(self) -> Customer:
        found = self.table.customer(CUSTOMER, self.stripe.clock())
        assert found
        return found

    @property
    def log(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.output.getvalue().splitlines()]


def load() -> ModuleType:
    sys.modules.pop("evergreen.processor.handler", None)
    return importlib.import_module("evergreen.processor.handler")


def save_key(key: str) -> None:
    boto3.client("ssm").put_parameter(Name=KEY_NAME, Value=key, Type="SecureString", Overwrite=True)


@pytest.fixture
def environment_variables(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("TABLE_NAME", TABLE)
    monkeypatch.setenv("STRIPE_KEY_PARAMETER", KEY_NAME)
    with mock_aws():
        create_table()
        save_key(KEY)
        yield


@pytest.fixture
def processor(
    environment_variables: None,  # noqa: ARG001
    monkeypatch: pytest.MonkeyPatch,
) -> Processor:
    module = load()
    output = StringIO()
    for handler in module.logger.handlers:
        monkeypatch.setattr(handler, "stream", output)
    processor = Processor(module, output)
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
    assert processor.receive(processor.queue) == []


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
    broken = [
        StoredEvent(f"evt_other_{number}", event.type, event.group, event.received_at)
        for number, event in enumerate(other.events)
    ]
    processor.table.register(Customer("customer-2", "cus_2"), processor.stripe.clock())
    latest = processor.stripe.latest

    def fail_for_the_other(customer: Customer) -> Latest:
        if customer.id == "customer-2":
            raise StripeFailedError("APIError 500")
        return latest(customer)

    monkeypatch.setattr(processor.stripe, "latest", fail_for_the_other)
    processor.send(broken[0], processor.stripe.events[0], broken[1], processor.stripe.events[1])

    event = {"Records": [as_record(message) for message in processor.receive(processor.queue)]}
    answer = processor.module.handler(event, context())

    messages = {record["messageId"]: json.loads(record["body"]) for record in event["Records"]}
    failed = [messages[item["itemIdentifier"]]["event_id"] for item in answer["batchItemFailures"]]
    done = {message["event_id"] for message in messages.values()} - set(failed)
    assert set(failed) == {event_id for event_id in failed if event_id.startswith("evt_other")}
    assert failed
    assert done
    assert processor.customer.version == len(done)


def test_an_event_without_enough_time_goes_back_to_the_queue(processor: Processor) -> None:
    processor.send(processor.stripe.events[0])

    assert processor.run(seconds_left=14) == 3

    assert processor.customer.version == 0
    assert {line["exception_name"] for line in processor.log} == {"OutOfTimeError"}


@pytest.mark.usefixtures("environment_variables")
@pytest.mark.parametrize("key", ["rk_live_1", "sk_live_1", "a placeholder"])
def test_it_refuses_to_start_without_a_sandbox_key(key: str) -> None:
    save_key(key)

    with pytest.raises(NotASandboxKeyError) as error:
        load()
    assert key not in str(error.value)


@pytest.mark.usefixtures("environment_variables")
def test_a_new_key_is_used_when_the_old_one_is_five_minutes_old() -> None:
    module = load()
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
    assert (first["event_id"], first["event_type"]) == (created.id, created.type)
    assert (first["outcome"], first["customer"], first["version"]) == ("applied", "customer-1", 1)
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
