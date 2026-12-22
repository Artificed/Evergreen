import json
import sys
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import boto3
import pytest
from moto import mock_aws
from tables import Table, create_table, read_rows

import publish_again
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
            event = StoredEvent(f"evt_{minutes}", "customer.updated", "cus_1", moment)
            customer = Customer(f"customer-{minutes}", stripe_id=f"cus_{minutes}")
            table.receive([event])
            table.save(Change(event, customer, State(), saved_at=moment))
        yield boto3.client("sqs").create_queue(QueueName="evergreen-test-unpublished")["QueueUrl"]


def published_again() -> dict[str, Any]:
    return {
        row["message"]["id"]: row["published_again"]
        for row in read_rows()
        if "published_again" in row
    }


def test_the_messages_around_a_dead_letter_are_published_again(
    queue: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    sqs = boto3.client("sqs")
    sqs.send_message(
        QueueUrl=queue,
        MessageBody=dead_letter(MIDNIGHT - timedelta(minutes=2), MIDNIGHT + timedelta(minutes=3)),
    )
    monkeypatch.setattr(sys, "argv", ["publish_again.py", "test"])

    publish_again.main()

    assert published_again() == {"evt_-2": 1, "evt_3": 1}
    assert "2 messages are on their way again." in capsys.readouterr().out
    assert "Messages" not in sqs.receive_message(QueueUrl=queue)


@pytest.mark.usefixtures("queue")
def test_an_empty_queue_publishes_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["publish_again.py", "test"])

    publish_again.main()

    assert published_again() == {}
    assert "0 messages" in capsys.readouterr().out
