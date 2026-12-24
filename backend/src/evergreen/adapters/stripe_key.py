from collections.abc import Callable, Mapping
from functools import lru_cache

import certifi
import stripe
from aws_lambda_powertools.utilities.parameters import SSMProvider
from stripe import RequestsClient, StripeClient

from evergreen.adapters.stripe_api import connect

KEY_MAX_AGE_SECONDS = 300
CONNECT_SECONDS = 2
READ_SECONDS = 5
STAND_IN_KEY = "sk_test_stand_in"


@lru_cache(maxsize=1)
def client_for(key: str, read_seconds: int, address: str | None = None) -> StripeClient:
    return connect(key, RequestsClient(timeout=(CONNECT_SECONDS, read_seconds)), address)


def saved_key(
    parameters: SSMProvider, name: str, read_seconds: int = READ_SECONDS
) -> Callable[[], StripeClient]:
    def client() -> StripeClient:
        key = parameters.get(name, max_age=KEY_MAX_AGE_SECONDS, decrypt=True)
        return client_for(str(key), read_seconds)

    return client


def stripe_or_stand_in(
    settings: Mapping[str, str], parameters: SSMProvider
) -> Callable[[], StripeClient]:
    if address := settings.get("STRIPE_STAND_IN_URL"):
        stripe.ca_bundle_path = certifi.where()
        return lambda: client_for(STAND_IN_KEY, READ_SECONDS, address)
    return saved_key(parameters, settings["STRIPE_KEY_PARAMETER"])
