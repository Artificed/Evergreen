import os

from aws_lambda_powertools import Logger

from evergreen.errors import TemporaryError

logger = Logger(release=os.environ.get("RELEASE"))


def log_failure(message: str, error: Exception, *, given_up: bool | None = None) -> None:
    passes = isinstance(error, TemporaryError) and not given_up
    log = logger.warning if passes else logger.error
    log(message, exc_info=error, extra={"given_up": given_up})
