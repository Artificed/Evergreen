import argparse
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from itertools import batched
from time import sleep
from typing import TYPE_CHECKING, Any

import boto3
from shoppers import Shopper, everybody

from evergreen.adapters.profile_rows import profile_rows
from evergreen.adapters.table_rows import to_row
from evergreen.domain.customers import Customer

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient

KEPT = timedelta(hours=24)
ROWS_AT_ONCE = 25
WORKERS = 10

type Item = dict[str, Any]


def rows_of(shopper: Shopper, now: datetime) -> Iterator[Item]:
    customer = Customer(shopper.id, shopper.stripe_id, expires_at=now + KEPT)
    for row in profile_rows(customer, now).values():
        yield row.key | to_row(row.record)


def write(dynamodb: DynamoDBClient, table: str, rows: tuple[Item, ...]) -> int:
    left: Any = {table: [{"PutRequest": {"Item": row}} for row in rows]}
    while left:
        left = dynamodb.batch_write_item(RequestItems=left)["UnprocessedItems"]
        if left:
            sleep(1)
    return len(rows)


def seed(dynamodb: DynamoDBClient, table: str, run: int, shoppers: int, now: datetime) -> int:
    rows = (row for shopper in everybody(run, shoppers) for row in rows_of(shopper, now))
    with ThreadPoolExecutor(WORKERS) as pool:
        batches = batched(rows, ROWS_AT_ONCE, strict=False)
        return sum(pool.map(lambda batch: write(dynamodb, table, batch), batches))


def main() -> None:
    parser = argparse.ArgumentParser(description="Save the made-up customers of a drill.")
    parser.add_argument("environment", help="like pr-0")
    parser.add_argument("run", type=int, help="the minute in which the drill starts")
    parser.add_argument("shoppers", type=int, help="how many customers sign up")
    arguments = parser.parse_args()
    table = f"evergreen-{arguments.environment}-app"
    now = datetime.now(UTC)
    rows = seed(boto3.client("dynamodb"), table, arguments.run, arguments.shoppers, now)
    print(f"Saved {arguments.shoppers:,} customers in {rows:,} rows of {table}.")


if __name__ == "__main__":
    main()
