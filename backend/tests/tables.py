import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import boto3
from boto3.dynamodb.types import TypeDeserializer

from evergreen.adapters.billing_table import BillingTable
from evergreen.adapters.demo_table import DemoTable
from evergreen.adapters.event_store import DynamoEventStore
from evergreen.adapters.lists import INDEX
from evergreen.adapters.table_rows import unpack
from evergreen.domain.changes import StoredEvent
from evergreen.domain.customers import Customer
from evergreen.domain.events import StripeEvent
from evergreen.domain.experiments import Experiment

TABLE = "evergreen-test-app"
MODULE = Path(__file__).parents[2] / "infrastructure/modules/evergreen"
LISTED_VALUES = json.loads((MODULE / "listed-values.json").read_text())


def create_table(name: str = TABLE) -> None:
    boto3.client("dynamodb").create_table(
        TableName=name,
        BillingMode="PAY_PER_REQUEST",
        KeySchema=[
            {"AttributeName": "pk", "KeyType": "HASH"},
            {"AttributeName": "sk", "KeyType": "RANGE"},
        ],
        AttributeDefinitions=[
            {"AttributeName": name, "AttributeType": "S"}
            for name in ("pk", "sk", "listed_in", "listed_by")
        ],
        GlobalSecondaryIndexes=[
            {
                "IndexName": INDEX,
                "KeySchema": [
                    {"AttributeName": "listed_in", "KeyType": "HASH"},
                    {"AttributeName": "listed_by", "KeyType": "RANGE"},
                ],
                "Projection": {"ProjectionType": "INCLUDE", "NonKeyAttributes": LISTED_VALUES},
            }
        ],
    )


def read(name: str, value: Any) -> Any:  # noqa: ANN401
    if "B" not in value:
        return TypeDeserializer().deserialize(value)
    text = unpack(value["B"])
    return json.loads(text) if name == "message" else text


def read_rows() -> list[dict[str, Any]]:
    rows = boto3.client("dynamodb").scan(TableName=TABLE)["Items"]
    return [{name: read(name, value) for name, value in row.items()} for row in rows]


class Table(BillingTable):
    def __init__(self) -> None:
        super().__init__(boto3.client("dynamodb"), TABLE)

    def receive(self, events: Iterable[StoredEvent]) -> None:
        store = DynamoEventStore(boto3.client("dynamodb"), TABLE)
        for event in events:
            resource = {
                "id": event.resource_id,
                "object": "dispute" if event.charge_id else "subscription",
                "charge": event.charge_id,
                "default_payment_method": event.new_card,
            }
            before = {"default_payment_method": None} if event.new_card else {}
            store.save(
                StripeEvent(
                    id=event.id,
                    type=event.type,
                    customer_id=None,
                    group=event.group,
                    created=int(event.created.timestamp()),
                    api_version=None,
                    body=json.dumps({"data": {"object": resource, "previous_attributes": before}}),
                ),
                event.received_at,
            )

    def save_experiment(self, customer: Customer, experiment: Experiment) -> None:
        DemoTable(boto3.client("dynamodb"), TABLE).save_experiment(customer, experiment)

    @property
    def timeline(self) -> list[dict[str, Any]]:
        entries = [row for row in read_rows() if row["sk"].startswith("TIMELINE#")]
        fields = [{name: row[name] for name in row.keys() - {"pk", "sk"}} for row in entries]
        return sorted(fields, key=lambda entry: int(entry["version"]))

    @property
    def outbox(self) -> list[dict[str, Any]]:
        messages = [row["message"] for row in read_rows() if row["pk"].startswith("OUTBOX#")]
        return sorted(messages, key=lambda message: int(message["version"]))

    @property
    def invoice_statuses(self) -> dict[str, str]:
        return {row["id"]: row["status"] for row in read_rows() if row["sk"].startswith("INVOICE#")}
