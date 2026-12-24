import logging
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from functools import lru_cache
from typing import Any

import certifi
import stripe
from aws_lambda_powertools.utilities.parameters import SSMProvider
from stripe import HTTPClient, RequestsClient, StripeClient

from evergreen.adapters.aws import read_secret
from evergreen.errors import TemporaryError
from evergreen.time_left import TimeLeft

API_VERSION = "2026-11-18.endive"
SANDBOX_KEYS = ("sk_test_", "rk_test_")
NOT_SAVED_YET = "not saved yet"
FAKE_STRIPE_KEY = "sk_test_fake"
CONNECT_SECONDS = 2
READ_SECONDS = 5
SECONDS_TO_SAVE = 2

logging.getLogger("stripe").setLevel(logging.WARNING)
logging.getLogger("urllib3").setLevel(logging.ERROR)


class NotASandboxKeyError(Exception):
    pass


class MissingStripeKeyError(NotASandboxKeyError):
    pass


class StripeFailedError(Exception):
    pass


class StripeBusyError(StripeFailedError, TemporaryError):
    pass


class StripeDownError(StripeFailedError, TemporaryError):
    pass


class DeadlineClient(HTTPClient):
    name = RequestsClient.name

    def __init__(self, client: HTTPClient, seconds: float, time_left: TimeLeft) -> None:
        super().__init__()
        self._client = client
        self._seconds = seconds
        self._time_left = time_left

    def request(self, *asked: Any, **settings: Any) -> Any:  # noqa: ANN401
        self._time_left.check(self._seconds)
        return self._client.request(*asked, **settings)


def connect(
    key: str, http_client: HTTPClient | None = None, address: str | None = None
) -> StripeClient:
    if key == NOT_SAVED_YET:
        raise MissingStripeKeyError("There is no Stripe key in this environment yet.")
    if not key.startswith(SANDBOX_KEYS):
        raise NotASandboxKeyError("Only keys that start with sk_test_ or rk_test_ are accepted.")
    return StripeClient(
        key,
        stripe_version=API_VERSION,
        base_addresses={"api": address} if address else {},
        max_network_retries=1,
        http_client=http_client,
    )


@lru_cache(maxsize=1)
def client_for(
    key: str,
    read_seconds: int,
    address: str | None = None,
    time_left: TimeLeft | None = None,
) -> StripeClient:
    timeout = (CONNECT_SECONDS, read_seconds)
    client: HTTPClient = RequestsClient(timeout=timeout)
    if time_left:
        client = DeadlineClient(client, sum(timeout) + SECONDS_TO_SAVE, time_left)
    return connect(key, client, address)


def client_from_parameter(
    parameters: SSMProvider,
    name: str,
    read_seconds: int = READ_SECONDS,
    time_left: TimeLeft | None = None,
) -> Callable[[], StripeClient]:
    def client() -> StripeClient:
        return client_for(read_secret(parameters, name), read_seconds, time_left=time_left)

    return client


def client_from_settings(
    settings: Mapping[str, str], parameters: SSMProvider, time_left: TimeLeft
) -> Callable[[], StripeClient]:
    if address := settings.get("FAKE_STRIPE_URL"):
        stripe.ca_bundle_path = certifi.where()
        return lambda: client_for(FAKE_STRIPE_KEY, READ_SECONDS, address, time_left)
    return client_from_parameter(parameters, settings["STRIPE_KEY_PARAMETER"], time_left=time_left)


def error_class(error: stripe.StripeError) -> type[StripeFailedError]:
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
        raise error_class(error)(" ".join(str(fact) for fact in facts if fact)) from None


def unless_missing[T](ask: Callable[[], T]) -> T | None:
    try:
        return ask()
    except stripe.InvalidRequestError as error:
        if error.code != "resource_missing":
            raise
        return None
