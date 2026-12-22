import logging

from stripe import HTTPClient, StripeClient

API_VERSION = "2026-11-18.endive"
SANDBOX_KEYS = ("sk_test_", "rk_test_")

logging.getLogger("stripe").setLevel(logging.WARNING)


class NotASandboxKeyError(Exception):
    pass


def connect(key: str, http_client: HTTPClient | None = None) -> StripeClient:
    if not key.startswith(SANDBOX_KEYS):
        raise NotASandboxKeyError("Only keys that start with sk_test_ or rk_test_ are accepted.")
    return StripeClient(
        key, stripe_version=API_VERSION, max_network_retries=1, http_client=http_client
    )
