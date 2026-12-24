import sys
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import boto3
import pytest
from moto import mock_aws
from saved_customers import DAY, NOW, make_customer, make_subscription, save, send_receipt
from simulated_stripe import make_invoice
from tables import TABLE, Table, create_table

import restore_rows
from evergreen.adapters.table_rows import to_row
from evergreen.domain.invoices import InvoiceStatus

COPY = "evergreen-test-app-restored"

type Rows = dict[tuple[str, str], Any]


def rows_of(table: str) -> Rows:
    rows = boto3.client("dynamodb").scan(TableName=table)["Items"]
    return {(row["pk"]["S"], row["sk"]["S"]): row for row in rows}


def lose(rows: Rows, *kinds: str) -> Rows:
    lost = {name: row for name, row in rows.items() if restore_rows.kind(row) in kinds}
    for row in lost.values():
        key: Any = {"pk": row["pk"], "sk": row["sk"]}
        boto3.client("dynamodb").delete_item(TableName=TABLE, Key=key)
    return lost


def run(monkeypatch: pytest.MonkeyPatch, *more: str) -> None:
    monkeypatch.setattr(sys, "argv", ["restore_rows.py", "test", COPY, *more])
    restore_rows.main()


@pytest.fixture
def before() -> Iterator[Rows]:
    with mock_aws():
        create_table()
        create_table(COPY)
        table = Table()
        invoice = make_invoice(1, NOW, InvoiceStatus.PAID)
        save(table, make_subscription(), invoices=[invoice])
        send_receipt(table, "demo-1", invoice)
        old = make_customer(2, expires_at=NOW + timedelta(seconds=1))
        save(table, make_subscription(), customer=old)
        rows = rows_of(TABLE)
        ended = to_row({"expires_at": int((NOW - DAY).timestamp())})
        for (partition, _), row in rows.items():
            item = row | ended if partition == "CUSTOMER#demo-2" else row
            boto3.client("dynamodb").put_item(TableName=COPY, Item=item)
        yield rows


def test_only_what_is_missing_comes_back(
    before: Rows, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    lost = lose(before, "TIMELINE", "INBOX", "DONE", "NOW#PROFILE", "STRIPE")
    gone = {name for name in lost if name[0] == "CUSTOMER#demo-2"}
    save(Table(), make_subscription(seats=3))
    now = rows_of(TABLE)

    run(monkeypatch, "--write")

    after = rows_of(TABLE)
    assert after == now | {name: row for name, row in lost.items() if name not in gone}
    assert "rows were copied back." in capsys.readouterr().out


def test_without_write_the_missing_rows_are_only_counted(
    before: Rows, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    lose(before, "INBOX", "NOW#ACCESS")
    left = rows_of(TABLE)

    run(monkeypatch)

    assert rows_of(TABLE) == left
    lines = [line.split() for line in capsys.readouterr().out.splitlines()]
    assert lines == [["1", "INBOX"], ["1", "NOW#ACCESS"], ["2", "rows", "are", "missing."]]


def test_a_message_that_was_already_sent_does_not_come_back(
    before: Rows, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert lose(before, "OUTBOX")

    run(monkeypatch, "--write")

    assert "0 rows were copied back." in capsys.readouterr().out


def test_a_row_that_was_saved_again_in_the_meantime_stays(
    before: Rows, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    [name] = lose(before, "INBOX")
    newer = before[name] | to_row({"subject": "Newer"})
    find = restore_rows.missing_rows

    def find_and_save(*known: Any) -> Any:  # noqa: ANN401
        found = find(*known)
        boto3.client("dynamodb").put_item(TableName=TABLE, Item=newer)
        return found

    monkeypatch.setattr(restore_rows, "missing_rows", find_and_save)

    run(monkeypatch, "--write")

    assert rows_of(TABLE)[name] == newer
    assert "0 rows were copied back." in capsys.readouterr().out
