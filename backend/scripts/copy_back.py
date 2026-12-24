import argparse
from collections import Counter
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import boto3

from evergreen.adapters.table_rows import from_row, is_expired

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient

type Item = dict[str, Any]

MESSAGES = "OUTBOX#"


def scan(dynamodb: DynamoDBClient, table: str, **options: Any) -> Iterator[Item]:  # noqa: ANN401
    pages = dynamodb.get_paginator("scan").paginate(TableName=table, ConsistentRead=True, **options)
    for page in pages:
        yield from page["Items"]


def name(row: Item) -> tuple[str, str]:
    return row["pk"]["S"], row["sk"]["S"]


def missing_rows(dynamodb: DynamoDBClient, table: str, copy: str, now: datetime) -> list[Item]:
    known = {name(row) for row in scan(dynamodb, table, ProjectionExpression="pk, sk")}
    return [
        row
        for row in scan(dynamodb, copy)
        if name(row) not in known
        and not row["pk"]["S"].startswith(MESSAGES)
        and not is_expired(from_row(row), now)
    ]


def kind(row: Item) -> str:
    partition, sort = name(row)
    if not partition.startswith("CUSTOMER#"):
        return partition.split("#")[0]
    return sort if sort.startswith("NOW#") else sort.split("#")[0]


def put_back(dynamodb: DynamoDBClient, table: str, row: Item) -> bool:
    try:
        dynamodb.put_item(TableName=table, Item=row, ConditionExpression="attribute_not_exists(pk)")
    except dynamodb.exceptions.ConditionalCheckFailedException:
        return False
    return True


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Copy the rows that an environment has lost from a restored table."
    )
    parser.add_argument("environment", help="like staging or production")
    parser.add_argument("copy", help="the name of the restored table")
    parser.add_argument("--write", action="store_true", help="copy them, not only count them")
    chosen = parser.parse_args()

    dynamodb, table = boto3.client("dynamodb"), f"evergreen-{chosen.environment}-app"
    rows = missing_rows(dynamodb, table, chosen.copy, datetime.now(UTC))
    for each, count in sorted(Counter(map(kind, rows)).items()):
        print(f"{count:>6} {each}")
    print(f"{len(rows)} rows are missing.")
    if chosen.write:
        copied = [row for row in rows if put_back(dynamodb, table, row)]
        print(f"{len(copied)} rows were copied back.")


if __name__ == "__main__":
    main()
