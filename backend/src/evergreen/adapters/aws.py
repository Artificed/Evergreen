from typing import TYPE_CHECKING

from botocore import exceptions
from botocore.config import Config

if TYPE_CHECKING:
    from aws_lambda_powertools.utilities.parameters import SSMProvider

SECRET_MAX_AGE_SECONDS = 300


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
    if isinstance(error, exceptions.ClientError):
        return error.response["ResponseMetadata"]["RetryAttempts"] > 0
    return isinstance(error, exceptions.ConnectionError | exceptions.HTTPClientError)
