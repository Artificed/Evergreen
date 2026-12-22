import pytest
from hypothesis import settings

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
