import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from moto import mock_aws
from saved_customers import DAY, NOW, make_customer
from tables import TABLE, Table, create_table

from evergreen.adapters import table_rows
from evergreen.adapters.table_rows import IncompleteBatchError, pack, unpack

ADAPTERS = Path(table_rows.__file__).parent
DATABASE = Path(__file__).parents[3] / "docs/database.md"
PREFIX = re.compile(r'[A-Z]+#[A-Z#]*|(?<=key\(")[A-Z]+')


@pytest.fixture
def table(monkeypatch: pytest.MonkeyPatch) -> Iterator[Table]:
    monkeypatch.setattr(table_rows, "WAITS", (0, 0))
    with mock_aws():
        create_table()
        yield Table()


def leave_out(monkeypatch: pytest.MonkeyPatch, table: Table, times: int) -> list[int]:
    client, asked = table._client, []  # noqa: SLF001
    read = client.batch_get_item

    def read_one_less(**request: Any) -> Any:  # noqa: ANN401
        wanted = request["RequestItems"][TABLE]
        asked.append(len(wanted["Keys"]))
        if len(asked) > times:
            return read(**request)
        *now, later = wanted["Keys"]
        found: Any = read(RequestItems={TABLE: wanted | {"Keys": now}}) if now else {}
        rest = {TABLE: wanted | {"Keys": [later]}}
        return {"Responses": {}, **found, "UnprocessedKeys": rest}

    monkeypatch.setattr(client, "batch_get_item", read_one_less)
    return asked


def test_many_customers_are_read_in_the_order_that_was_asked_for(table: Table) -> None:
    for number in range(40):
        table.register(make_customer(number, NOW - DAY if number == 7 else NOW + DAY), NOW)
    wanted = [f"demo-{number}" for number in reversed(range(41))]

    found = table.customers(wanted, NOW)

    assert [each.id for each in found] == [
        each for each in wanted if each not in {"demo-7", "demo-40"}
    ]
    assert found[0] == table.customer("demo-39", NOW)
    assert table.customers([], NOW) == []


def test_what_the_table_left_out_is_asked_for_again(
    table: Table, monkeypatch: pytest.MonkeyPatch
) -> None:
    table.register(make_customer(1), NOW)
    asked = leave_out(monkeypatch, table, times=2)

    [customer] = table.customers(["demo-1"], NOW)

    assert customer.id == "demo-1"
    assert asked == [6, 1, 1]


def test_a_customer_is_never_shown_with_missing_rows(
    table: Table, monkeypatch: pytest.MonkeyPatch
) -> None:
    table.register(make_customer(1), NOW)
    leave_out(monkeypatch, table, times=3)

    with pytest.raises(IncompleteBatchError):
        table.customers(["demo-1"], NOW)


def test_a_packed_text_is_smaller_and_comes_back_the_same() -> None:
    text = '{"name": "Zo\u00eb"}' * 100

    assert unpack(pack(text)) == text
    assert len(pack(text)) < len(text) / 10


def test_the_same_text_is_always_packed_the_same_way() -> None:
    assert pack("a") == pack("a")


def test_the_document_has_every_kind_of_row() -> None:
    code = "".join(file.read_text() for file in ADAPTERS.glob("*.py")).replace("}#", "#")
    document = DATABASE.read_text()

    assert {prefix for prefix in PREFIX.findall(code) if f"`{prefix}" not in document} == set()
