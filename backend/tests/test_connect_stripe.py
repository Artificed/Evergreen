import json
import sys
from collections.abc import Iterator, Mapping
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, urlsplit

import boto3
import pytest
from botocore.stub import Stubber
from moto import mock_aws
from stripe import HTTPClient, StripeClient

import connect_stripe
import stripe_setup
from evergreen.adapters import stripe_client
from evergreen.adapters.stripe_client import API_VERSION
from evergreen.domain.events import HANDLED_EVENTS

if TYPE_CHECKING:
    from mypy_boto3_apigatewayv2 import ApiGatewayV2Client
    from mypy_boto3_ssm import SSMClient

ADDRESS = "https://abc123.execute-api.us-east-1.amazonaws.com"
KEY = "alias/evergreen-nonproduction"
SECRET_NAME = "/evergreen/staging/stripe/webhook-secret"  # noqa: S105


class FakeStripe(HTTPClient):
    name = "fake"

    def __init__(self) -> None:
        super().__init__()
        self.endpoints: dict[str, dict[str, Any]] = {}
        self.versions: set[str] = set()

    def add(self, **fields: object) -> dict[str, Any]:
        endpoint_id = f"we_{len(self.endpoints) + 1}"
        self.endpoints[endpoint_id] = {
            "id": endpoint_id,
            "object": "webhook_endpoint",
            "livemode": False,
            "metadata": {},
            **fields,
        }
        return self.endpoints[endpoint_id]

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str] | None,
        post_data: Any = None,  # noqa: ANN401
        **_: object,
    ) -> tuple[str, int, Mapping[str, str]]:
        self.versions.add((headers or {})["Stripe-Version"])
        path = urlsplit(url).path
        answer: dict[str, Any]
        if method == "get":
            answer = {
                "object": "list",
                "url": path,
                "has_more": False,
                "data": [
                    endpoint for endpoint in self.endpoints.values() if "deleted" not in endpoint
                ],
            }
        elif method == "delete":
            self.endpoints[path.rsplit("/", 1)[1]]["deleted"] = True
            answer = {"id": path.rsplit("/", 1)[1], "object": "webhook_endpoint", "deleted": True}
        else:
            form = parse_qs(post_data)
            created = self.add(
                url=form["url"][0],
                api_version=form["api_version"][0],
                enabled_events=[form[name][0] for name in form if name.startswith("enabled_")],
                metadata={
                    label: form[f"metadata[{label}]"][0] for label in ("evergreen", "environment")
                },
            )
            answer = {**created, "secret": f"whsec_{created['id']}_9zQx"}
        return json.dumps(answer), 200, {}

    def active(self) -> list[str]:
        return [name for name, endpoint in self.endpoints.items() if "deleted" not in endpoint]


@pytest.fixture
def ssm() -> Iterator[SSMClient]:
    with mock_aws():
        client = boto3.client("ssm")
        client.put_parameter(Name=SECRET_NAME, Value="random", Type="SecureString", KeyId=KEY)
        yield client


@pytest.fixture
def server() -> FakeStripe:
    return FakeStripe()


@pytest.fixture
def stripe(server: FakeStripe) -> StripeClient:
    return stripe_client.connect("sk_test_fake", http_client=server)


def gateway_with(*pages: list[str]) -> ApiGatewayV2Client:
    client = boto3.client("apigatewayv2")
    stubber = Stubber(client)
    for number, names in enumerate(pages, start=1):
        items = [
            {
                "Name": name,
                "ApiEndpoint": f"https://{name}.example.com",
                "ProtocolType": "HTTP",
                "RouteSelectionExpression": "$request.method $request.path",
            }
            for name in names
        ]
        more = {"NextToken": str(number)} if number < len(pages) else {}
        stubber.add_response("get_apis", {"Items": items, **more})
    stubber.activate()
    return client


def saved_secret(ssm: SSMClient) -> str:
    return ssm.get_parameter(Name=SECRET_NAME, WithDecryption=True)["Parameter"]["Value"]


def test_the_endpoint_gets_our_events_in_our_version(
    server: FakeStripe, stripe: StripeClient, ssm: SSMClient
) -> None:
    endpoint_id = connect_stripe.connect(stripe, ssm, "staging", ADDRESS)

    created = server.endpoints[endpoint_id]
    assert created["url"] == f"{ADDRESS}/webhooks/stripe"
    assert set(created["enabled_events"]) == HANDLED_EVENTS
    assert created["api_version"] == API_VERSION
    assert server.versions == {API_VERSION}


def test_a_broken_endpoint_can_not_hold_back_payments() -> None:
    assert "invoice.created" not in HANDLED_EVENTS


def test_the_secret_is_saved_with_the_key_it_already_had(
    stripe: StripeClient, ssm: SSMClient
) -> None:
    connect_stripe.connect(stripe, ssm, "staging", ADDRESS)

    assert saved_secret(ssm) == "whsec_we_1_9zQx"
    [parameter] = ssm.describe_parameters()["Parameters"]
    assert (parameter["Type"], parameter["KeyId"]) == ("SecureString", KEY)


def test_running_it_again_replaces_only_the_endpoint_of_that_environment(
    server: FakeStripe, stripe: StripeClient, ssm: SSMClient
) -> None:
    server.add(metadata={"evergreen": "preview"})
    server.add(metadata={})
    first = connect_stripe.connect(stripe, ssm, "staging", ADDRESS)
    second = connect_stripe.connect(stripe, ssm, "staging", ADDRESS)

    assert server.active() == ["we_1", "we_2", second]
    assert first != second
    assert saved_secret(ssm) == f"whsec_{second}_9zQx"


def test_nothing_is_created_without_a_place_for_the_secret(
    server: FakeStripe, stripe: StripeClient, ssm: SSMClient
) -> None:
    with pytest.raises(SystemExit, match="Apply infrastructure/bootstrap first"):
        connect_stripe.connect(stripe, ssm, "production", ADDRESS)

    assert server.endpoints == {}


def test_a_new_endpoint_is_removed_when_its_secret_can_not_be_saved(
    server: FakeStripe,
    stripe: StripeClient,
    ssm: SSMClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connected = connect_stripe.connect(stripe, ssm, "staging", ADDRESS)

    def fail(**_: object) -> None:
        raise PermissionError

    monkeypatch.setattr(ssm, "put_parameter", fail)
    with pytest.raises(PermissionError):
        connect_stripe.connect(stripe, ssm, "staging", ADDRESS)

    assert server.active() == [connected]


def test_a_preview_replaces_the_one_before(
    server: FakeStripe, stripe: StripeClient, ssm: SSMClient
) -> None:
    ssm.put_parameter(
        Name="/evergreen/preview/stripe/webhook-secret",
        Value="random",
        Type="SecureString",
        KeyId=KEY,
    )
    connect_stripe.connect(stripe, ssm, "staging", ADDRESS)
    connect_stripe.connect(stripe, ssm, "pr-1", ADDRESS)
    connect_stripe.connect(stripe, ssm, "pr-12", ADDRESS)

    assert [server.endpoints[name]["metadata"]["environment"] for name in server.active()] == [
        "staging",
        "pr-12",
    ]


def test_only_the_named_environment_is_disconnected(
    server: FakeStripe,
    stripe: StripeClient,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    server.add(metadata={"evergreen": "staging", "environment": "staging"})
    server.add(metadata={"evergreen": "preview", "environment": "pr-12"})
    monkeypatch.setenv("STRIPE_API_KEY", "rk_test_fake")
    monkeypatch.setattr(stripe_client, "connect", lambda _: stripe)

    for environment, left in (("pr-1", ["we_1", "we_2"]), ("pr-12", ["we_1"])):
        monkeypatch.setattr(sys, "argv", ["connect_stripe.py", environment, "--remove"])
        connect_stripe.main()
        assert server.active() == left

    assert capsys.readouterr().out.splitlines() == [
        "Stripe wasn't sending events to pr-1.",
        "Stripe no longer sends events to pr-12.",
    ]


@pytest.mark.parametrize("key", ["sk_live_1", "rk_live_1", "pk_test_1", "sk_org_test_1", "x"])
def test_only_sandbox_keys_are_accepted(key: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STRIPE_API_KEY", key)

    with pytest.raises(SystemExit, match="isn't a sandbox key"):
        stripe_setup.ask_for_key()


def test_the_secret_and_the_key_are_never_printed(
    server: FakeStripe,
    ssm: SSMClient,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    real_connect = stripe_client.connect
    monkeypatch.setattr(stripe_client, "connect", lambda key: real_connect(key, server))
    monkeypatch.setattr(stripe_setup, "getpass", lambda _: "rk_test_typed_7kWv")
    monkeypatch.setattr(sys, "argv", ["connect_stripe.py", "staging"])
    monkeypatch.setattr(connect_stripe, "address_of", lambda *_: ADDRESS)

    connect_stripe.main()

    printed = capsys.readouterr()
    assert "we_1 now sends its events to staging." in printed.out
    assert "9zQx" not in printed.out + printed.err
    assert "7kWv" not in printed.out + printed.err
    assert saved_secret(ssm) == "whsec_we_1_9zQx"


@pytest.mark.parametrize("name", ["pr-1", "pr-12", "staging"])
def test_the_address_is_found_by_the_name_of_the_environment(name: str) -> None:
    gateway = gateway_with(
        ["another-project", "evergreen-pr-12-http"],
        ["evergreen-pr-1-http", "evergreen-staging-http"],
    )

    address = connect_stripe.address_of(gateway, name)

    assert address == f"https://evergreen-{name}-http.example.com"


def test_an_environment_has_to_be_deployed_first() -> None:
    with pytest.raises(SystemExit, match="Deploy pr-1 first"):
        connect_stripe.address_of(gateway_with(["evergreen-pr-12-http"]), "pr-1")


def test_an_address_is_never_a_guess() -> None:
    gateway = gateway_with(["evergreen-production-http"], ["evergreen-production-http"])

    with pytest.raises(SystemExit, match="2 APIs are called evergreen-production-http"):
        connect_stripe.address_of(gateway, "production")


def test_all_previews_share_one_secret() -> None:
    assert [
        connect_stripe.kind_of(name) for name in ("pr-1", "pr-12", "staging", "production")
    ] == [
        "preview",
        "preview",
        "staging",
        "production",
    ]


@pytest.mark.parametrize("name", ["preview", "pr-", "pr-1x", "local"])
def test_an_unknown_environment_is_refused(name: str) -> None:
    with pytest.raises(SystemExit, match="a preview like pr-12"):
        connect_stripe.kind_of(name)
