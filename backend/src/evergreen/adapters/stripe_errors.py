from collections.abc import Callable, Iterator
from contextlib import contextmanager

import stripe

from evergreen.log import TemporaryError


class StripeFailedError(Exception):
    pass


class StripeBusyError(StripeFailedError, TemporaryError):
    pass


@contextmanager
def without_details() -> Iterator[None]:
    try:
        yield
    except stripe.StripeError as error:
        facts = (type(error).__name__, error.http_status, error.code, error.request_id)
        busy = isinstance(error, stripe.RateLimitError)
        failure = StripeBusyError if busy else StripeFailedError
        raise failure(" ".join(str(fact) for fact in facts if fact)) from None


def unless_missing[T](ask: Callable[[], T]) -> T | None:
    try:
        return ask()
    except stripe.InvalidRequestError as error:
        if error.code != "resource_missing":
            raise
        return None
