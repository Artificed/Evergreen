import time
from collections.abc import Iterable, Iterator
from itertools import batched
from typing import TYPE_CHECKING

from evergreen.adapters.table_rows import Row, from_row
from evergreen.domain.records import Record

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient
    from mypy_boto3_dynamodb.type_defs import BatchGetItemOutputTypeDef

KEYS_AT_ONCE = 100
WAITS = (0.05, 0.1, 0.2, 0.4)


class NotEverythingReadError(Exception):
    pass


def read_batch(client: DynamoDBClient, table: str, keys: Iterable[Row]) -> Iterator[Record]:
    for some in batched(keys, KEYS_AT_ONCE, strict=False):
        found: BatchGetItemOutputTypeDef = client.batch_get_item(
            RequestItems={table: {"Keys": list(some), "ConsistentRead": True}}
        )
        yield from map(from_row, found["Responses"].get(table, []))
        for wait in WAITS:
            if not found["UnprocessedKeys"]:
                break
            time.sleep(wait)
            found = client.batch_get_item(RequestItems=found["UnprocessedKeys"])
            yield from map(from_row, found["Responses"].get(table, []))
        if found["UnprocessedKeys"]:
            raise NotEverythingReadError
