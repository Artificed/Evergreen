from collections.abc import Callable
from functools import lru_cache

from aws_lambda_powertools.utilities.parameters import SSMProvider
from stripe import RequestsClient, StripeClient

from evergreen.adapters.stripe_api import connect

KEY_MAX_AGE_SECONDS = 300
CONNECT_SECONDS = 2
READ_SECONDS = 5


@lru_cache(maxsize=1)
def client_for(key: str, read_seconds: int) -> StripeClient:
    return connect(key, RequestsClient(timeout=(CONNECT_SECONDS, read_seconds)))


def saved_key(
    parameters: SSMProvider, name: str, read_seconds: int = READ_SECONDS
) -> Callable[[], StripeClient]:
    def client() -> StripeClient:
        key = parameters.get(name, max_age=KEY_MAX_AGE_SECONDS, decrypt=True)
        return client_for(str(key), read_seconds)

    return client
