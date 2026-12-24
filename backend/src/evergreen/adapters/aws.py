from http import HTTPStatus
from typing import TYPE_CHECKING

from aws_lambda_powertools.utilities.parameters.exceptions import GetParameterError
from botocore import exceptions
from botocore.config import Config

if TYPE_CHECKING:
    from aws_lambda_powertools.utilities.parameters import SSMProvider

SECRET_MAX_AGE_SECONDS = 300
THROTTLED = frozenset(
    {
        "ProvisionedThroughputExceeded",
        "ProvisionedThroughputExceededException",
        "RequestLimitExceeded",
        "RequestThrottled",
        "ThrottlingError",
        "ThrottlingException",
    }
)


def give_up_after(tries: int) -> Config:
    return Config(
        connect_timeout=1,
        read_timeout=2,
        retries={"mode": "standard", "total_max_attempts": tries},
    )


FAIL_FAST = give_up_after(2)
PATIENT = give_up_after(4)


def read_secret(parameters: SSMProvider, name: str) -> str:
    return str(parameters.get(name, max_age=SECRET_MAX_AGE_SECONDS, decrypt=True))


def aws_is_down(error: Exception) -> bool:
    cause = error.__context__ if isinstance(error, GetParameterError) else error
    if isinstance(cause, exceptions.ClientError):
        answer = cause.response
        codes = {reason["Code"] for reason in answer.get("CancellationReasons", [])}
        failed = answer["ResponseMetadata"]["HTTPStatusCode"] >= HTTPStatus.INTERNAL_SERVER_ERROR
        return failed or not THROTTLED.isdisjoint({answer["Error"]["Code"], *codes})
    return isinstance(cause, exceptions.ConnectionError | exceptions.HTTPClientError)
