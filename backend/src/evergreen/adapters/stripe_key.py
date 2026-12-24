from collections.abc import Callable, Mapping
from functools import lru_cache
from typing import Any

import certifi
import stripe
from aws_lambda_powertools.utilities.parameters import SSMProvider
from stripe import HTTPClient, RequestsClient, StripeClient

from evergreen.adapters.stripe_api import connect
from evergreen.time_left import TimeLeft

KEY_MAX_AGE_SECONDS = 300
CONNECT_SECONDS = 2
READ_SECONDS = 5
SECONDS_TO_SAVE = 2
STAND_IN_KEY = "sk_test_stand_in"


class PunctualClient(HTTPClient):
    name = RequestsClient.name

    def __init__(self, client: HTTPClient, seconds: float, time_left: TimeLeft) -> None:
        super().__init__()
        self._client = client
        self._seconds = seconds
        self._time_left = time_left

    def request(self, *asked: Any, **settings: Any) -> Any:  # noqa: ANN401
        self._time_left.check(self._seconds)
        return self._client.request(*asked, **settings)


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
        client = PunctualClient(client, sum(timeout) + SECONDS_TO_SAVE, time_left)
    return connect(key, client, address)


def saved_key(
    parameters: SSMProvider,
    name: str,
    read_seconds: int = READ_SECONDS,
    time_left: TimeLeft | None = None,
) -> Callable[[], StripeClient]:
    def client() -> StripeClient:
        key = parameters.get(name, max_age=KEY_MAX_AGE_SECONDS, decrypt=True)
        return client_for(str(key), read_seconds, time_left=time_left)

    return client


def stripe_or_stand_in(
    settings: Mapping[str, str], parameters: SSMProvider, time_left: TimeLeft
) -> Callable[[], StripeClient]:
    if address := settings.get("STRIPE_STAND_IN_URL"):
        stripe.ca_bundle_path = certifi.where()
        return lambda: client_for(STAND_IN_KEY, READ_SECONDS, address, time_left)
    return saved_key(parameters, settings["STRIPE_KEY_PARAMETER"], time_left=time_left)
