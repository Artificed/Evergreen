import argparse
import os
from getpass import getpass
from typing import TYPE_CHECKING, cast

import boto3
from stripe import StripeClient

from evergreen.adapters.stripe_events import API_VERSION
from evergreen.domain.events import HANDLED_EVENTS

if TYPE_CHECKING:
    from mypy_boto3_ssm import SSMClient
    from stripe.params import WebhookEndpointCreateParams

SANDBOX_KEYS = ("sk_test_", "rk_test_")


def sandbox_key() -> str:
    key = os.environ.get("STRIPE_API_KEY") or getpass("Stripe sandbox key: ")
    if not key.startswith(SANDBOX_KEYS):
        raise SystemExit("That isn't a sandbox key. Those start with sk_test_ or rk_test_.")
    return key


def key_of(ssm: SSMClient, name: str) -> str:
    pages = ssm.get_paginator("describe_parameters").paginate(
        ParameterFilters=[{"Key": "Name", "Option": "Equals", "Values": [name]}]
    )
    for page in pages:
        for parameter in page["Parameters"]:
            return parameter["KeyId"]
    raise SystemExit(f"{name} doesn't exist here. Apply infrastructure/bootstrap first.")


def connect(stripe: StripeClient, ssm: SSMClient, environment: str, address: str) -> str:
    secret_name = f"/evergreen/{environment}/stripe/webhook-secret"
    key_id = key_of(ssm, secret_name)
    endpoints = stripe.v1.webhook_endpoints
    older = [
        endpoint.id
        for endpoint in endpoints.list({"limit": 100}).auto_paging_iter()
        if endpoint.metadata.to_dict().get("evergreen") == environment
    ]

    settings = {
        "url": f"{address.rstrip('/')}/webhooks/stripe",
        "enabled_events": sorted(HANDLED_EVENTS),
        "api_version": API_VERSION,
        "description": f"Evergreen {environment}",
        "metadata": {"evergreen": environment},
    }
    created = endpoints.create(cast("WebhookEndpointCreateParams", settings))
    try:
        ssm.put_parameter(
            Name=secret_name,
            Value=str(created.secret),
            Type="SecureString",
            KeyId=key_id,
            Overwrite=True,
        )
    except Exception:
        endpoints.delete(created.id)
        raise
    for endpoint_id in older:
        endpoints.delete(endpoint_id)
    return created.id


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Point a Stripe sandbox at an environment and save the signing secret."
    )
    parser.add_argument("environment", choices=["preview", "staging", "production"])
    parser.add_argument("address", help="like https://abc123.execute-api.us-east-1.amazonaws.com")
    chosen = parser.parse_args()
    if not chosen.address.startswith("https://"):
        parser.error("the address has to start with https://")

    stripe = StripeClient(sandbox_key(), stripe_version=API_VERSION)
    endpoint_id = connect(stripe, boto3.client("ssm"), chosen.environment, chosen.address)
    print(f"{endpoint_id} now sends its events to {chosen.environment}.")
    print("A running function can keep using the old secret for up to 5 minutes.")


if __name__ == "__main__":
    main()
