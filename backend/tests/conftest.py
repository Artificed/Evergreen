import logging
from collections.abc import Iterator
from threading import RLock
from typing import Any

import pytest
from api_tools import Api, environment_of_the_api
from fake_stripe import FakeStripe
from hypothesis import settings
from lambda_tools import log_handlers
from moto import mock_aws
from moto.dynamodb.responses import DynamoHandler
from shop import Shop

from evergreen.adapters import stripe_client

settings.register_profile(
    "quick", max_examples=500, deadline=None, database=None, derandomize=False, print_blob=True
)
settings.register_profile("full", settings.get_profile("quick"), max_examples=10_000)
settings.load_profile("quick")


@pytest.fixture(autouse=True, scope="session")
def dynamodb_handles_one_request_at_a_time() -> Iterator[None]:
    lock, handle = RLock(), DynamoHandler.call_action

    def handle_alone(handler: DynamoHandler) -> Any:  # noqa: ANN401
        with lock:
            return handle(handler)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(DynamoHandler, "call_action", handle_alone)
        yield


@pytest.fixture(autouse=True, scope="session")
def dynamodb_only_answers_consistent_reads() -> Iterator[None]:
    handle = DynamoHandler.call_action

    def handle_consistent(handler: DynamoHandler) -> Any:  # noqa: ANN401
        action = handler.get_endpoint_name(handler.headers)
        asked = getattr(handler, "params", {})
        tables = asked["RequestItems"].values() if action == "BatchGetItem" else [asked]
        if action in {"BatchGetItem", "GetItem", "Query"} and "IndexName" not in asked:
            assert all(table.get("ConsistentRead") for table in tables), f"{action} {asked}"
        return handle(handler)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(DynamoHandler, "call_action", handle_consistent)
        yield


@pytest.fixture(autouse=True)
def environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("RELEASE", "abc123")
    monkeypatch.setenv("POWERTOOLS_SERVICE_NAME", "test")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "testing")


@pytest.fixture
def stripe() -> FakeStripe:
    return FakeStripe()


@pytest.fixture
def lambda_log_level() -> Iterator[None]:
    root = logging.getLogger()
    before = root.level
    root.setLevel(logging.INFO)
    yield
    root.setLevel(before)


@pytest.fixture
def api(
    stripe: FakeStripe,
    lambda_log_level: None,  # noqa: ARG001
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Api]:
    monkeypatch.setattr(stripe_client, "RequestsClient", lambda **_: stripe)
    stripe_client.client_for.cache_clear()
    with mock_aws():
        for name, value in environment_of_the_api().items():
            monkeypatch.setenv(name, value)
        api = Api(stripe, monkeypatch)
        for handler in log_handlers():
            monkeypatch.setattr(handler, "stream", api.output)
        yield api
    stripe_client.client_for.cache_clear()


@pytest.fixture
def shop(api: Api, stripe: FakeStripe) -> Shop:
    return Shop(api, stripe)
