import json
from types import SimpleNamespace
from typing import Any

from evergreen.api.app import app
from evergreen.api.handler import handler

CONTEXT: Any = SimpleNamespace(
    function_name="evergreen-test-api",
    memory_limit_in_mb=1024,
    invoked_function_arn="arn:aws:lambda:us-east-1:123456789012:function:evergreen-test-api",
    aws_request_id="11111111-2222-3333-4444-555555555555",
)


def request(method: str, path: str) -> Any:  # noqa: ANN401
    route = f"{method} {path}"
    return handler(
        {
            "version": "2.0",
            "routeKey": route,
            "rawPath": path,
            "rawQueryString": "",
            "headers": {"host": "abc.execute-api.us-east-1.amazonaws.com"},
            "requestContext": {
                "http": {
                    "method": method,
                    "path": path,
                    "protocol": "HTTP/1.1",
                    "sourceIp": "192.0.2.1",
                    "userAgent": "pytest",
                },
                "requestId": "request-1",
                "routeKey": route,
                "stage": "$default",
            },
            "isBase64Encoded": False,
        },
        CONTEXT,
    )


def test_hello_says_which_environment_and_release_answered() -> None:
    response = request("GET", "/v1/hello")

    assert response["statusCode"] == 200
    assert json.loads(response["body"]) == {
        "message": "Hello from Evergreen",
        "environment": "test",
        "release": "abc123",
    }


def test_unknown_route_is_a_404() -> None:
    assert request("GET", "/v1/nothing")["statusCode"] == 404


def test_every_route_starts_with_the_version() -> None:
    assert all(path.startswith("/v1/") for path in app.openapi()["paths"])


def test_operations_are_named_after_their_function() -> None:
    assert app.openapi()["paths"]["/v1/hello"]["get"]["operationId"] == "hello"
