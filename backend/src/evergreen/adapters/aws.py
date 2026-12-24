from botocore import exceptions
from botocore.config import Config


def give_up_after(tries: int) -> Config:
    return Config(
        connect_timeout=1,
        read_timeout=2,
        retries={"mode": "standard", "total_max_attempts": tries},
    )


FAIL_FAST = give_up_after(2)
PATIENT = give_up_after(4)


def aws_is_down(error: Exception) -> bool:
    if isinstance(error, exceptions.ClientError):
        return error.response["ResponseMetadata"]["RetryAttempts"] > 0
    return isinstance(error, exceptions.ConnectionError | exceptions.HTTPClientError)
