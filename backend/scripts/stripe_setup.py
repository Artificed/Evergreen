import os
from getpass import getpass
from typing import TYPE_CHECKING

from evergreen.adapters.stripe_client import SANDBOX_KEYS

if TYPE_CHECKING:
    from mypy_boto3_ssm import SSMClient


def ask_for_key(prefixes: tuple[str, ...] = SANDBOX_KEYS) -> str:
    key = os.environ.get("STRIPE_API_KEY") or getpass("Stripe sandbox key: ")
    if not key.startswith(SANDBOX_KEYS):
        raise SystemExit("That isn't a sandbox key. Those start with sk_test_ or rk_test_.")
    if not key.startswith(prefixes):
        raise SystemExit(f"This needs a key that starts with {' or '.join(prefixes)}.")
    return key


def encryption_key_of(ssm: SSMClient, name: str) -> str:
    pages = ssm.get_paginator("describe_parameters").paginate(
        ParameterFilters=[{"Key": "Name", "Option": "Equals", "Values": [name]}]
    )
    for page in pages:
        for parameter in page["Parameters"]:
            return parameter["KeyId"]
    raise SystemExit(f"{name} doesn't exist here. Apply infrastructure/bootstrap first.")


def save_secret(ssm: SSMClient, name: str, value: str, encryption_key: str) -> None:
    ssm.put_parameter(
        Name=name, Value=value, Type="SecureString", KeyId=encryption_key, Overwrite=True
    )
