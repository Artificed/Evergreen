import argparse
import time
from collections.abc import Callable
from typing import TYPE_CHECKING

import boto3
import stripe
from stripe import StripeClient

from evergreen.adapters import stripe_client
from stripe_setup import ask_for_key, encryption_key_of, save_secret

if TYPE_CHECKING:
    from mypy_boto3_ssm import SSMClient

RESTRICTED = ("rk_test_",)
NOBODY = "cus_nobody"

type Check = Callable[[StripeClient], object]


def move_a_missing_clock(client: StripeClient) -> object:
    clocks = client.v1.test_helpers.test_clocks
    return clocks.advance("clock_missing", {"frozen_time": int(time.time())})


CHECKS: dict[str, dict[str, Check]] = {
    "processor": {
        "billing_clock_read": lambda client: client.v1.test_helpers.test_clocks.list({"limit": 1}),
        "charge_read": lambda client: client.v1.charges.list({"limit": 1}),
        "entitlement_read": lambda client: client.v1.entitlements.active_entitlements.list(
            {"customer": NOBODY}
        ),
        "invoice_read": lambda client: client.v1.invoices.list({"limit": 1}),
        "subscription_read": lambda client: client.v1.subscriptions.list({"limit": 1}),
    },
    "api": {
        "billing_clock_write": move_a_missing_clock,
        "checkout_session_write": lambda client: client.v1.checkout.sessions.expire(
            "cs_test_missing"
        ),
        "customer_portal_write": lambda client: client.v1.billing_portal.sessions.create(
            {"customer": NOBODY}
        ),
        "customer_write": lambda client: client.v1.customers.update(NOBODY, {}),
        "invoice_write": lambda client: client.v1.invoices.pay("in_missing"),
        "payment_method_write": lambda client: client.v1.payment_methods.attach(
            "pm_missing", {"customer": NOBODY}
        ),
        "plan_read": lambda client: client.v1.prices.list({"limit": 1}),
        "subscription_write": lambda client: client.v1.subscriptions.update("sub_missing", {}),
    },
    "refunder": {
        "credit_note_write": lambda client: client.v1.credit_notes.create(
            {"invoice": "in_missing", "amount": 1}
        ),
    },
}


def missing_permissions(client: StripeClient, function: str) -> list[str]:
    missing = []
    for permission, check in CHECKS[function].items():
        try:
            check(client)
        except stripe.PermissionError:
            missing.append(permission)
        except stripe.InvalidRequestError:
            continue
        except stripe.AuthenticationError:
            raise SystemExit("Stripe doesn't accept this key.") from None
    return missing


def save_key(
    client: StripeClient, ssm: SSMClient, environment: str, function: str, key: str
) -> None:
    name = f"/evergreen/{environment}/stripe/{function}-key"
    encryption_key = encryption_key_of(ssm, name)
    if missing := missing_permissions(client, function):
        raise SystemExit(f"Nothing was saved, the key still needs {', '.join(missing)}.")
    save_secret(ssm, name, key, encryption_key)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Save a restricted Stripe key for one of the functions."
    )
    parser.add_argument("environment", choices=["preview", "staging", "production"])
    parser.add_argument("function", choices=sorted(CHECKS), nargs="?", default="processor")
    chosen = parser.parse_args()

    key = ask_for_key(RESTRICTED)
    client = stripe_client.connect(key)
    save_key(client, boto3.client("ssm"), chosen.environment, chosen.function, key)
    print(f"The {chosen.function} in {chosen.environment} can use Stripe now.")
    print("A running function can keep using an older key for up to 5 minutes.")


if __name__ == "__main__":
    main()
