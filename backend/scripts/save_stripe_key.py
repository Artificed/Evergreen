import argparse
from collections.abc import Callable
from typing import TYPE_CHECKING

import boto3
import stripe
from stripe import StripeClient

from evergreen.adapters import stripe_api
from stripe_setup import ask_for_key, encryption_key_of, save_secret

if TYPE_CHECKING:
    from mypy_boto3_ssm import SSMClient

RESTRICTED = ("rk_test_",)
READS: dict[str, Callable[[StripeClient], object]] = {
    "billing_clock_read": lambda client: client.v1.test_helpers.test_clocks.list({"limit": 1}),
    "charge_read": lambda client: client.v1.charges.list({"limit": 1}),
    "entitlement_read": lambda client: client.v1.entitlements.active_entitlements.list(
        {"customer": "cus_nobody"}
    ),
    "invoice_read": lambda client: client.v1.invoices.list({"limit": 1}),
    "subscription_read": lambda client: client.v1.subscriptions.list({"limit": 1}),
}


def missing_permissions(client: StripeClient) -> list[str]:
    missing = []
    for permission, read in READS.items():
        try:
            read(client)
        except stripe.PermissionError:
            missing.append(permission)
        except stripe.InvalidRequestError:
            continue
        except stripe.AuthenticationError:
            raise SystemExit("Stripe doesn't accept this key.") from None
    return missing


def save_key(client: StripeClient, ssm: SSMClient, environment: str, key: str) -> None:
    name = f"/evergreen/{environment}/stripe/processor-key"
    encryption_key = encryption_key_of(ssm, name)
    if missing := missing_permissions(client):
        raise SystemExit(f"Nothing was saved, the key still needs {', '.join(missing)}.")
    save_secret(ssm, name, key, encryption_key)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Save the restricted Stripe key that the processor reads with."
    )
    parser.add_argument("environment", choices=["preview", "staging", "production"])
    chosen = parser.parse_args()

    key = ask_for_key(RESTRICTED)
    save_key(stripe_api.connect(key), boto3.client("ssm"), chosen.environment, key)
    print(f"The processor in {chosen.environment} can read from Stripe now.")
    print("A running function can keep using an older key for up to 5 minutes.")


if __name__ == "__main__":
    main()
