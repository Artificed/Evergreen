from collections.abc import Callable, Iterator
from contextlib import contextmanager

import stripe

from evergreen.errors import TemporaryError


class StripeFailedError(Exception):
    pass


class StripeBusyError(StripeFailedError, TemporaryError):
    pass


class StripeDownError(StripeFailedError, TemporaryError):
    pass


def kind_of(error: stripe.StripeError) -> type[StripeFailedError]:
    if isinstance(error, stripe.RateLimitError):
        return StripeBusyError
    if isinstance(error, stripe.APIConnectionError | stripe.APIError):
        return StripeDownError
    return StripeFailedError


@contextmanager
def without_details() -> Iterator[None]:
    try:
        yield
    except stripe.StripeError as error:
        facts = (type(error).__name__, error.http_status, error.code, error.request_id)
        raise kind_of(error)(" ".join(str(fact) for fact in facts if fact)) from None


def unless_missing[T](ask: Callable[[], T]) -> T | None:
    try:
        return ask()
    except stripe.InvalidRequestError as error:
        if error.code != "resource_missing":
            raise
        return None
