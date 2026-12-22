import json
import sys
from collections.abc import Iterator, Mapping
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

import boto3
import pytest
from moto import mock_aws
from stripe import HTTPClient

import save_stripe_key
from evergreen.adapters import stripe_api

if TYPE_CHECKING:
    from mypy_boto3_ssm import SSMClient

ENCRYPTION_KEY = "alias/evergreen-nonproduction"
SLOT = "/evergreen/staging/stripe/processor-key"
KEY = "rk_test_only_for_tests_7kWv"
ENDPOINTS = {
    "/v1/charges": "charge_read",
    "/v1/entitlements/active_entitlements": "entitlement_read",
    "/v1/invoices": "invoice_read",
    "/v1/subscriptions": "subscription_read",
    "/v1/test_helpers/test_clocks": "billing_clock_read",
}


class FakeStripe(HTTPClient):
    name = "fake"

    def __init__(self, *refused: str, known: bool = True) -> None:
        super().__init__()
        self.refused = refused
        self.known = known

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str] | None,  # noqa: ARG002
        post_data: Any = None,  # noqa: ANN401, ARG002
        **_: object,
    ) -> tuple[str, int, Mapping[str, str]]:
        assert method == "get"
        permission = ENDPOINTS[urlsplit(url).path]
        if not self.known:
            return json.dumps({"error": {"message": "Invalid API Key provided"}}), 401, {}
        if permission in self.refused:
            return json.dumps({"error": {"message": "This key can't do that"}}), 403, {}
        if permission == "entitlement_read":
            return json.dumps({"error": {"message": "No such customer"}}), 400, {}
        return json.dumps({"object": "list", "data": [], "has_more": False}), 200, {}


@pytest.fixture
def ssm() -> Iterator[SSMClient]:
    with mock_aws():
        client = boto3.client("ssm")
        client.put_parameter(Name=SLOT, Value="random", Type="SecureString", KeyId=ENCRYPTION_KEY)
        yield client


def saved(ssm: SSMClient) -> str:
    return ssm.get_parameter(Name=SLOT, WithDecryption=True)["Parameter"]["Value"]


def save(ssm: SSMClient, server: FakeStripe, environment: str = "staging") -> None:
    save_stripe_key.save_key(stripe_api.connect(KEY, server), ssm, environment, KEY)


def test_a_key_with_every_permission_is_saved_with_the_same_encryption_key(
    ssm: SSMClient,
) -> None:
    save(ssm, FakeStripe())

    assert saved(ssm) == KEY
    [parameter] = ssm.describe_parameters()["Parameters"]
    assert (parameter["Type"], parameter["KeyId"]) == ("SecureString", ENCRYPTION_KEY)


def test_a_key_that_can_not_read_enough_is_not_saved(ssm: SSMClient) -> None:
    with pytest.raises(SystemExit, match=r"still needs charge_read, invoice_read\."):
        save(ssm, FakeStripe("invoice_read", "charge_read"))

    assert saved(ssm) == "random"


def test_a_key_that_stripe_does_not_know_is_not_saved(ssm: SSMClient) -> None:
    with pytest.raises(SystemExit, match="doesn't accept this key"):
        save(ssm, FakeStripe(known=False))

    assert saved(ssm) == "random"


def test_an_environment_without_a_slot_is_an_error(ssm: SSMClient) -> None:
    with pytest.raises(SystemExit, match="Apply infrastructure/bootstrap first"):
        save(ssm, FakeStripe(), environment="production")


def test_a_key_with_full_access_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STRIPE_API_KEY", "sk_test_1")
    monkeypatch.setattr(sys, "argv", ["save_stripe_key.py", "staging"])

    with pytest.raises(SystemExit, match="starts with rk_test_"):
        save_stripe_key.main()


def test_the_key_is_never_printed(
    ssm: SSMClient, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    connect = stripe_api.connect
    monkeypatch.setattr(stripe_api, "connect", lambda key: connect(key, FakeStripe()))
    monkeypatch.setenv("STRIPE_API_KEY", KEY)
    monkeypatch.setattr(sys, "argv", ["save_stripe_key.py", "staging"])

    save_stripe_key.main()

    printed = capsys.readouterr()
    assert "The processor in staging can read from Stripe now." in printed.out
    assert KEY[-4:] not in printed.out + printed.err
    assert saved(ssm) == KEY
