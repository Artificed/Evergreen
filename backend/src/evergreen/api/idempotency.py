from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from aws_lambda_powertools.utilities.idempotency import (
    DynamoDBPersistenceLayer,
    IdempotencyConfig,
    idempotent_function,
)
from aws_lambda_powertools.utilities.idempotency.exceptions import (
    IdempotencyAlreadyInProgressError,
    IdempotencyValidationError,
)
from aws_lambda_powertools.utilities.idempotency.serialization.pydantic import PydanticSerializer
from pydantic import BaseModel

from evergreen.api.errors import Problem

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient

KEEP_ANSWERS = timedelta(hours=24)


class SavedAnswers:
    def __init__(self, client: DynamoDBClient, table: str) -> None:
        self.table = DynamoDBPersistenceLayer(
            table_name=table, key_attr="pk", expiry_attr="expires_at", boto3_client=client
        )
        self.config = IdempotencyConfig(
            event_key_jmespath="key",
            payload_validation_jmespath="request",
            expires_after_seconds=int(KEEP_ANSWERS.total_seconds()),
            hash_function="sha256",
            raise_on_no_idempotency_key=True,
        )


@dataclass(frozen=True, slots=True)
class Once:
    answers: SavedAnswers
    key: str | None
    context: Any

    def run[Answer: BaseModel](
        self,
        action: str,
        owner: str,
        act: Callable[[], Answer],
        model: type[Answer],
        request: BaseModel | None = None,
    ) -> Answer:
        if self.key is None:
            return act()

        def first_time(*, call: dict[str, Any]) -> Answer:  # noqa: ARG001
            return act()

        self.answers.config.register_lambda_context(self.context)
        run_once = idempotent_function(
            first_time,
            data_keyword_argument="call",
            persistence_store=self.answers.table,
            config=self.answers.config,
            output_serializer=PydanticSerializer(model),
            key_prefix=action,
        )
        call = {
            "key": f"{owner} {self.key}",
            "request": request.model_dump(mode="json") if request else {},
        }
        try:
            answer: Answer = run_once(call=call)
        except IdempotencyAlreadyInProgressError:
            raise Problem("request-in-progress") from None
        except IdempotencyValidationError:
            raise Problem("key-reused") from None
        return answer
