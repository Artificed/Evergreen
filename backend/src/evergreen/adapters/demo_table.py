from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING

from evergreen.adapters.customer_rows import CARD, MOVE, customer_row, experiment_row
from evergreen.adapters.table_rows import NewRow, Row, expiry, key, put_request, to_row
from evergreen.domain.customers import ClockMove, Customer, FailingCard
from evergreen.domain.demo import (
    DEMOS_A_DAY,
    DEMOS_A_DAY_FOR_ONE_VISITOR,
    DemoLimitError,
    VisitorLimitError,
    day_of,
)
from evergreen.domain.experiments import Experiment
from evergreen.domain.records import failing_card_record, move_record
from evergreen.domain.refusals import Refusal, RefusedError

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient

KEEP_COUNTS = timedelta(days=2)


class DemoTable:
    def __init__(self, client: DynamoDBClient, table: str) -> None:
        self._client = client
        self._table = table

    def save_move(self, customer: Customer, move: ClockMove) -> None:
        self._save(customer_row(customer, MOVE, move_record(move)))

    def save_failing_card(self, customer: Customer, card: FailingCard) -> None:
        self._save(customer_row(customer, CARD, failing_card_record(card)))

    def save_experiment(self, customer: Customer, experiment: Experiment) -> None:
        try:
            self._save(experiment_row(customer, experiment))
        except self._client.exceptions.TransactionCanceledException as error:
            raise RefusedError(Refusal.EXPERIMENT_RUNNING) from error

    def _save(self, row: NewRow) -> None:
        self._client.transact_write_items(TransactItems=[{"Put": put_request(self._table, row)}])


def counter_key(day: date, counter: str) -> Row:
    return key(f"LIMIT#DEMO#{day}", counter)


class DemoLimits:
    def __init__(self, client: DynamoDBClient, table: str) -> None:
        self._client = client
        self._table = table

    def take(self, visitor: str, now: datetime) -> None:
        if not self._count(f"VISITOR#{visitor}", now, DEMOS_A_DAY_FOR_ONE_VISITOR):
            raise VisitorLimitError
        if not self._count("EVERYONE", now, DEMOS_A_DAY):
            raise DemoLimitError

    def give_back(self, visitor: str, now: datetime) -> None:
        for counter in (f"VISITOR#{visitor}", "EVERYONE"):
            self._client.update_item(
                TableName=self._table,
                Key=counter_key(day_of(now), counter),
                UpdateExpression="ADD used :one",
                ExpressionAttributeValues=to_row({":one": -1}),
            )

    def _count(self, counter: str, now: datetime, limit: int) -> bool:
        try:
            self._client.update_item(
                TableName=self._table,
                Key=counter_key(day_of(now), counter),
                UpdateExpression="ADD used :one SET expires_at = :expires_at",
                ConditionExpression="attribute_not_exists(used) OR used < :limit",
                ExpressionAttributeValues=to_row(
                    {
                        ":one": 1,
                        ":limit": limit,
                        ":expires_at": expiry(now + KEEP_COUNTS)["expires_at"],
                    }
                ),
            )
        except self._client.exceptions.ConditionalCheckFailedException:
            return False
        return True
