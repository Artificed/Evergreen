import json
import sys
from collections.abc import Iterator, Mapping
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

import boto3
import pytest
from fake_stripe import listed
from moto import mock_aws
from stripe import HTTPClient

import save_stripe_key
from evergreen.adapters import stripe_client

if TYPE_CHECKING:
    from mypy_boto3_ssm import SSMClient

ENCRYPTION_KEY = "alias/evergreen-nonproduction"
SLOTS = {name: f"/evergreen/staging/stripe/{name}-key" for name in ("api", "processor", "refunder")}
KEY = "rk_test_only_for_tests_7kWv"
READS = {
    "charges": "charge_read",
    "entitlements/active_entitlements": "entitlement_read",
    "invoices": "invoice_read",
    "prices": "plan_read",
    "subscriptions": "subscription_read",
    "test_helpers/test_clocks": "billing_clock_read",
}
WRITES = {
    "billing_portal/sessions": "customer_portal_write",
    "checkout/sessions/cs_test_missing/expire": "checkout_session_write",
    "customers/cus_nobody": "customer_write",
    "invoices/in_missing/pay": "invoice_write",
    "payment_methods/pm_missing/attach": "payment_method_write",
    "subscriptions/sub_missing": "subscription_write",
    "test_helpers/test_clocks/clock_missing/advance": "billing_clock_write",
}
REFUNDS = {"credit_notes": "credit_note_write"}


class FakePermissions(HTTPClient):
    name = "fake"

    def __init__(self, *refused: str, known: bool = True) -> None:
        super().__init__()
        self.refused = refused
        self.known = known
        self.checked: set[str] = set()

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str] | None,  # noqa: ARG002
        post_data: Any = None,  # noqa: ANN401, ARG002
        **_: object,
    ) -> tuple[str, int, Mapping[str, str]]:
        path = urlsplit(url).path.removeprefix("/v1/")
        permission = (READS if method == "get" else WRITES | REFUNDS)[path]
        self.checked.add(permission)
        if not self.known:
            return json.dumps({"error": {"message": "Invalid API Key provided"}}), 401, {}
        if permission in self.refused:
            return json.dumps({"error": {"message": "This key can't do that"}}), 403, {}
        if method == "post" or permission == "entitlement_read":
            return json.dumps({"error": {"code": "resource_missing"}}), 404, {}
        return json.dumps(listed([])), 200, {}


@pytest.fixture
def ssm() -> Iterator[SSMClient]:
    with mock_aws():
        client = boto3.client("ssm")
        for name in SLOTS.values():
            client.put_parameter(
                Name=name, Value="random", Type="SecureString", KeyId=ENCRYPTION_KEY
            )
        yield client


def saved(ssm: SSMClient, function: str = "processor") -> str:
    name = SLOTS[function]
    return ssm.get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"]


def save(
    ssm: SSMClient,
    server: FakePermissions,
    function: str = "processor",
    environment: str = "staging",
) -> None:
    client = stripe_client.connect(KEY, server)
    save_stripe_key.save_key(client, ssm, environment, function, KEY)


@pytest.mark.parametrize("function", SLOTS)
def test_a_key_with_every_permission_is_saved_with_the_same_encryption_key(
    ssm: SSMClient, function: str
) -> None:
    save(ssm, FakePermissions(), function)

    assert {name for name in SLOTS if saved(ssm, name) == KEY} == {function}
    parameters = {each["Name"]: each for each in ssm.describe_parameters()["Parameters"]}
    parameter = parameters[SLOTS[function]]
    assert (parameter["Type"], parameter["KeyId"]) == ("SecureString", ENCRYPTION_KEY)


def test_every_function_is_checked_for_its_own_permissions(ssm: SSMClient) -> None:
    processor, api, refunder = FakePermissions(), FakePermissions(), FakePermissions()

    save(ssm, processor)
    save(ssm, api, "api")
    save(ssm, refunder, "refunder")

    assert processor.checked == set(READS.values()) - {"plan_read"}
    assert api.checked == {*WRITES.values(), "plan_read"}
    assert refunder.checked == set(REFUNDS.values())


@pytest.mark.parametrize(
    ("function", "refused"),
    [
        ("processor", ("charge_read", "invoice_read")),
        ("api", ("customer_write", "plan_read", "subscription_write")),
        ("refunder", ("credit_note_write",)),
    ],
)
def test_a_key_that_can_not_do_enough_is_not_saved(
    ssm: SSMClient, function: str, refused: tuple[str, ...]
) -> None:
    with pytest.raises(SystemExit, match=f"still needs {', '.join(refused)}"):
        save(ssm, FakePermissions(*refused), function)

    assert saved(ssm, function) == "random"


def test_a_key_that_stripe_does_not_know_is_not_saved(ssm: SSMClient) -> None:
    with pytest.raises(SystemExit, match="doesn't accept this key"):
        save(ssm, FakePermissions(known=False))

    assert saved(ssm) == "random"


def test_an_environment_without_a_slot_is_an_error(ssm: SSMClient) -> None:
    with pytest.raises(SystemExit, match="Apply infrastructure/bootstrap first"):
        save(ssm, FakePermissions(), "api", "production")


def test_a_key_with_full_access_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STRIPE_API_KEY", "sk_test_1")
    monkeypatch.setattr(sys, "argv", ["save_stripe_key.py", "staging"])

    with pytest.raises(SystemExit, match="starts with rk_test_"):
        save_stripe_key.main()


@pytest.mark.parametrize(
    ("arguments", "function"),
    [
        (["staging"], "processor"),
        (["staging", "processor"], "processor"),
        (["staging", "api"], "api"),
        (["staging", "refunder"], "refunder"),
    ],
)
def test_the_key_goes_to_the_chosen_function_and_is_never_printed(
    ssm: SSMClient,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    arguments: list[str],
    function: str,
) -> None:
    connect = stripe_client.connect
    monkeypatch.setattr(stripe_client, "connect", lambda key: connect(key, FakePermissions()))
    monkeypatch.setenv("STRIPE_API_KEY", KEY)
    monkeypatch.setattr(sys, "argv", ["save_stripe_key.py", *arguments])

    save_stripe_key.main()

    printed = capsys.readouterr()
    assert f"The {function} in staging can use Stripe now." in printed.out
    assert KEY[-4:] not in printed.out + printed.err
    assert saved(ssm, function) == KEY
