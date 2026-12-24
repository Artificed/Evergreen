import os

from aws_lambda_powertools import Logger

from evergreen.errors import TemporaryError

logger = Logger(release=os.environ.get("RELEASE"))


def log_failure(message: str, error: Exception, *, for_good: bool = False, **facts: object) -> None:
    passes = isinstance(error, TemporaryError) and not for_good
    log = logger.warning if passes else logger.error
    log(message, exc_info=error, extra=facts)
