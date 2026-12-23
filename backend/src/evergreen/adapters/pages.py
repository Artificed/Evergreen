from collections.abc import Callable
from typing import TYPE_CHECKING

from evergreen.adapters.table_rows import from_row
from evergreen.domain.records import Page, Record

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient
    from mypy_boto3_dynamodb.type_defs import QueryInputTypeDef


def read_page(
    client: DynamoDBClient, query: QueryInputTypeDef, limit: int, position: Callable[[Record], str]
) -> Page[Record]:
    query = {**query, "Limit": limit + 1}
    rows: list[Record] = []
    while len(rows) <= limit:
        found = client.query(**query)
        rows += map(from_row, found["Items"])
        if "LastEvaluatedKey" not in found:
            break
        query["ExclusiveStartKey"] = found["LastEvaluatedKey"]
    return Page(rows[:limit], position(rows[limit - 1]) if len(rows) > limit else None)
