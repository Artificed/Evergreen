from typing import TYPE_CHECKING

from evergreen.adapters.customer_rows import CARD, MOVE, customer_row, experiment_row
from evergreen.adapters.table_rows import NewRow, put_request
from evergreen.domain.customers import ClockMove, Customer, FailingCard
from evergreen.domain.experiments import Experiment
from evergreen.domain.plan_changes import Refusal, RefusedError
from evergreen.domain.records import failing_card_record, move_record

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient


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
