import argparse
import re
from typing import TYPE_CHECKING, cast

import boto3

from evergreen.adapters import stripe_client
from evergreen.domain.events import HANDLED_EVENTS
from stripe_setup import ask_for_key, encryption_key_of, save_secret

if TYPE_CHECKING:
    from mypy_boto3_apigatewayv2 import ApiGatewayV2Client
    from mypy_boto3_ssm import SSMClient
    from stripe import StripeClient
    from stripe.params import WebhookEndpointCreateParams


def endpoints_of(stripe: StripeClient, label: str, value: str) -> list[str]:
    return [
        endpoint.id
        for endpoint in stripe.v1.webhook_endpoints.list({"limit": 100}).auto_paging_iter()
        if endpoint.metadata.to_dict().get(label) == value
    ]


def connect(stripe: StripeClient, ssm: SSMClient, environment: str, address: str) -> str:
    kind = kind_of(environment)
    secret_name = f"/evergreen/{kind}/stripe/webhook-secret"
    encryption_key = encryption_key_of(ssm, secret_name)
    endpoints = stripe.v1.webhook_endpoints
    older = endpoints_of(stripe, "evergreen", kind)

    settings = {
        "url": f"{address}/webhooks/stripe",
        "enabled_events": sorted(HANDLED_EVENTS),
        "api_version": stripe_client.API_VERSION,
        "description": f"Evergreen {environment}",
        "metadata": {"evergreen": kind, "environment": environment},
    }
    created = endpoints.create(cast("WebhookEndpointCreateParams", settings))
    try:
        save_secret(ssm, secret_name, str(created.secret), encryption_key)
    except Exception:
        endpoints.delete(created.id)
        raise
    for endpoint_id in older:
        endpoints.delete(endpoint_id)
    return created.id


def disconnect(stripe: StripeClient, environment: str) -> list[str]:
    connected = endpoints_of(stripe, "environment", environment)
    for endpoint_id in connected:
        stripe.v1.webhook_endpoints.delete(endpoint_id)
    return connected


def kind_of(environment: str) -> str:
    if environment in ("staging", "production"):
        return environment
    if re.fullmatch(r"pr-[0-9]+", environment):
        return "preview"
    raise SystemExit("The environment is staging, production or a preview like pr-12.")


def address_of(gateway: ApiGatewayV2Client, environment: str) -> str:
    name = f"evergreen-{environment}-http"
    pages = gateway.get_paginator("get_apis").paginate()
    found = [api["ApiEndpoint"] for page in pages for api in page["Items"] if api["Name"] == name]
    if not found:
        raise SystemExit(f"{name} doesn't exist here. Deploy {environment} first.")
    if len(found) > 1:
        raise SystemExit(f"{len(found)} APIs are called {name}. Only the real one can stay.")
    return found[0]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Point a Stripe sandbox at an environment and save the signing secret."
    )
    parser.add_argument("environment", help="staging, production or a preview like pr-12")
    parser.add_argument("--remove", action="store_true", help="take its endpoint away again")
    asked = parser.parse_args()
    environment = asked.environment
    kind_of(environment)
    if asked.remove:
        removed = disconnect(stripe_client.connect(ask_for_key()), environment)
        change = "no longer sends" if removed else "wasn't sending"
        print(f"Stripe {change} events to {environment}.")
        return

    address = address_of(boto3.client("apigatewayv2"), environment)
    stripe = stripe_client.connect(ask_for_key())
    endpoint_id = connect(stripe, boto3.client("ssm"), environment, address)
    print(f"{endpoint_id} now sends its events to {environment}.")
    print("A running function can keep using the old secret for up to 5 minutes.")


if __name__ == "__main__":
    main()
