import logging

from stripe import HTTPClient, StripeClient

API_VERSION = "2026-11-18.endive"
SANDBOX_KEYS = ("sk_test_", "rk_test_")
NOT_SAVED_YET = "not saved yet"

logging.getLogger("stripe").setLevel(logging.WARNING)
logging.getLogger("urllib3").setLevel(logging.ERROR)


class NotASandboxKeyError(Exception):
    pass


class KeyNotSavedYetError(NotASandboxKeyError):
    pass


def connect(
    key: str, http_client: HTTPClient | None = None, address: str | None = None
) -> StripeClient:
    if key == NOT_SAVED_YET:
        raise KeyNotSavedYetError("There is no Stripe key in this environment yet.")
    if not key.startswith(SANDBOX_KEYS):
        raise NotASandboxKeyError("Only keys that start with sk_test_ or rk_test_ are accepted.")
    return StripeClient(
        key,
        stripe_version=API_VERSION,
        base_addresses={"api": address} if address else {},
        max_network_retries=1,
        http_client=http_client,
    )
