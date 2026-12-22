import os
from getpass import getpass

from evergreen.adapters.stripe_api import SANDBOX_KEYS


def ask_for_key() -> str:
    key = os.environ.get("STRIPE_API_KEY") or getpass("Stripe sandbox key: ")
    if not key.startswith(SANDBOX_KEYS):
        raise SystemExit("That isn't a sandbox key. Those start with sk_test_ or rk_test_.")
    return key
