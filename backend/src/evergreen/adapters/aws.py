from botocore import exceptions
from botocore.config import Config

FAIL_FAST = Config(
    connect_timeout=1,
    read_timeout=2,
    retries={"mode": "standard", "total_max_attempts": 2},
)


def aws_is_down(error: Exception) -> bool:
    if isinstance(error, exceptions.ClientError):
        return error.response["ResponseMetadata"]["RetryAttempts"] > 0
    return isinstance(error, exceptions.ConnectionError | exceptions.HTTPClientError)
