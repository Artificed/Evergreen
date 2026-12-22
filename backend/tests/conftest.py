import pytest


@pytest.fixture(autouse=True)
def environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("RELEASE", "abc123")
    monkeypatch.setenv("POWERTOOLS_SERVICE_NAME", "api")
