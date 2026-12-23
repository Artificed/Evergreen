from typing import TYPE_CHECKING

from evergreen.adapters.change_rows import NewRow, customer_row
from evergreen.adapters.experiment_rows import experiment_row
from evergreen.adapters.table_rows import to_row
from evergreen.domain.customers import ClockMove, Customer, FailingCard
from evergreen.domain.experiments import Experiment
from evergreen.domain.plan_changes import Refusal, RefusedError
from evergreen.domain.records import failing_card_record, move_record

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient
    from mypy_boto3_dynamodb.type_defs import PutTypeDef


class DemoTable:
    def __init__(self, client: DynamoDBClient, table: str) -> None:
        self._client = client
        self._table = table

    def save_move(self, customer: Customer, move: ClockMove) -> None:
        self._save(customer_row(customer, "NOW#MOVE", move_record(move)))

    def save_failing_card(self, customer: Customer, card: FailingCard) -> None:
        self._save(customer_row(customer, "NOW#CARD", failing_card_record(card)))

    def save_experiment(self, customer: Customer, experiment: Experiment) -> None:
        try:
            self._save(experiment_row(customer, experiment))
        except self._client.exceptions.TransactionCanceledException as error:
            raise RefusedError(Refusal.EXPERIMENT_RUNNING) from error

    def _save(self, row: NewRow) -> None:
        put: PutTypeDef = {"TableName": self._table, "Item": row.key | to_row(row.record)}
        if row.only_if:
            put["ConditionExpression"] = row.only_if
        if row.values:
            put["ExpressionAttributeValues"] = to_row(row.values)
        self._client.transact_write_items(TransactItems=[{"Put": put}])
