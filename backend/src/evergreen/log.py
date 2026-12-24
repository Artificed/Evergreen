import os

from aws_lambda_powertools import Logger

logger = Logger(release=os.environ.get("RELEASE"))


class TemporaryError(Exception):
    pass


def log_failure(message: str, error: Exception, *, for_good: bool = False, **facts: object) -> None:
    passes = isinstance(error, TemporaryError) and not for_good
    log = logger.warning if passes else logger.error
    log(message, exc_info=error, extra=facts)
