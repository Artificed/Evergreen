import logging
from collections.abc import Iterator

import pytest
from api_tools import Api, environment_of_the_api
from fake_stripe import FakeStripe
from hypothesis import settings
from moto import mock_aws
from shop import Shop

from evergreen.adapters import stripe_key

settings.register_profile(
    "quick", max_examples=500, deadline=None, database=None, derandomize=False, print_blob=True
)
settings.register_profile("full", settings.get_profile("quick"), max_examples=10_000)
settings.load_profile("quick")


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
    monkeypatch.setattr(stripe_key, "RequestsClient", lambda **_: stripe)
    stripe_key.client_for.cache_clear()
    with mock_aws():
        for name, value in environment_of_the_api().items():
            monkeypatch.setenv(name, value)
        api = Api(stripe, monkeypatch)
        for handler in api.module.logger.handlers:
            monkeypatch.setattr(handler, "stream", api.output)
        yield api
    stripe_key.client_for.cache_clear()


@pytest.fixture
def shop(api: Api, stripe: FakeStripe) -> Shop:
    return Shop(api, stripe)
