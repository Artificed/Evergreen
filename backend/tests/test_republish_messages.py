import json
import sys
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import boto3
import pytest
from moto import mock_aws
from tables import Table, create_table, read_rows

import republish_messages
from evergreen.domain.changes import Change, StoredEvent
from evergreen.domain.customers import Customer, State

MIDNIGHT = datetime(2026, 12, 23, tzinfo=UTC)


def dead_letter(first: datetime, last: datetime) -> str:
    return json.dumps(
        {
            "requestContext": {"condition": "RecordAgeExceeded"},
            "DDBStreamBatchInfo": {
                "approximateArrivalOfFirstRecord": first.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "approximateArrivalOfLastRecord": last.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "batchSize": 2,
            },
        }
    )


@pytest.fixture
def queue() -> Iterator[str]:
    with mock_aws():
        create_table()
        table = Table()
        for minutes in (-60, -2, 3, 60):
            moment = MIDNIGHT + timedelta(minutes=minutes)
            event = StoredEvent(f"evt_{minutes}", "customer.updated", "cus_1", moment, moment)
            customer = Customer(f"customer-{minutes}", stripe_id=f"cus_{minutes}")
            table.receive([event])
            table.save(Change(event, customer, State(), saved_at=moment))
        yield boto3.client("sqs").create_queue(QueueName="evergreen-test-unpublished")["QueueUrl"]


def outbox() -> dict[str, Any]:
    rows = [row for row in read_rows() if row["pk"].startswith("OUTBOX#")]
    return {row["message"]["id"]: row for row in rows}


def test_the_messages_around_a_dead_letter_are_published_again(
    queue: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    before = outbox()
    sqs = boto3.client("sqs")
    sqs.send_message(
        QueueUrl=queue,
        MessageBody=dead_letter(MIDNIGHT - timedelta(minutes=2), MIDNIGHT + timedelta(minutes=3)),
    )
    monkeypatch.setattr(sys, "argv", ["republish_messages.py", "test"])

    republish_messages.main()

    after = outbox()
    moved = {event_id for event_id in before if after[event_id]["sk"] != before[event_id]["sk"]}
    assert moved == {"evt_-2", "evt_3"}
    for event_id, row in after.items():
        assert row | {"pk": "", "sk": ""} == before[event_id] | {"pk": "", "sk": ""}
        assert row["sk"].endswith(f"#{event_id}")
    assert "2 messages are on their way again." in capsys.readouterr().out
    assert "Messages" not in sqs.receive_message(QueueUrl=queue)


def test_messages_that_fail_a_second_time_are_found_again(
    queue: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["republish_messages.py", "test"])
    first = dead_letter(MIDNIGHT - timedelta(minutes=2), MIDNIGHT + timedelta(minutes=3))
    boto3.client("sqs").send_message(QueueUrl=queue, MessageBody=first)
    republish_messages.main()
    capsys.readouterr()

    second = dead_letter(datetime.now(UTC), datetime.now(UTC))
    boto3.client("sqs").send_message(QueueUrl=queue, MessageBody=second)
    republish_messages.main()

    assert "2 messages are on their way again." in capsys.readouterr().out
    assert len(outbox()) == 4


@pytest.mark.usefixtures("queue")
def test_an_empty_queue_publishes_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["republish_messages.py", "test"])

    before = outbox()

    republish_messages.main()

    assert outbox() == before
    assert "0 messages" in capsys.readouterr().out
