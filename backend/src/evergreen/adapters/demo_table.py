from typing import TYPE_CHECKING

from evergreen.adapters.change_rows import customer_row
from evergreen.adapters.table_rows import to_row
from evergreen.domain.customers import ClockMove, Customer, FailingCard
from evergreen.domain.records import Record, failing_card_record, move_record

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient


class DemoTable:
    def __init__(self, client: DynamoDBClient, table: str) -> None:
        self._client = client
        self._table = table

    def save_move(self, customer: Customer, move: ClockMove) -> None:
        self._save(customer, "NOW#MOVE", move_record(move))

    def save_failing_card(self, customer: Customer, card: FailingCard) -> None:
        self._save(customer, "NOW#CARD", failing_card_record(card))

    def _save(self, customer: Customer, sort: str, record: Record) -> None:
        row = customer_row(customer, sort, record)
        item = row.key | to_row(row.record)
        self._client.transact_write_items(
            TransactItems=[{"Put": {"TableName": self._table, "Item": item}}]
        )
