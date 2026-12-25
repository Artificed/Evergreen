from pathlib import Path

import pytest
from api_tools import Api, claims_of
from operations import OPERATIONS
from shop import Shop, refused

from evergreen.api.app import app
from evergreen.api.auth import Role
from evergreen.api.errors import DOCS, KINDS
from evergreen.domain.refusals import Refusal

ERRORS = Path(__file__).parents[3] / "docs" / "errors.md"


def test_version_says_which_environment_and_release_answered(api: Api) -> None:
    answer = api.call("GET", "/v1/version")

    assert answer.status == 200
    assert answer.body == {"environment": "test", "release": "abc123"}


@pytest.mark.parametrize(("method", "path"), [("GET", "/v1/nothing"), ("DELETE", "/v1/version")])
def test_an_unknown_route_is_a_problem_with_the_request_id(
    api: Api, method: str, path: str
) -> None:
    answer = api.call(method, path)

    assert answer.headers["content-type"] == "application/problem+json"
    assert answer.status == 404
    assert answer.body == {
        "type": f"{DOCS}#not-found",
        "title": "This doesn't exist",
        "status": 404,
        "detail": "There is nothing at this address.",
        "request_id": "request-1",
    }


@pytest.mark.parametrize("body", [b"\xff", b"{"])
def test_a_body_that_isnt_json_is_an_invalid_request(api: Api, body: bytes) -> None:
    answer = api.call("POST", "/v1/checkout", claims=claims_of("demo-1"), raw=body)

    assert (answer.status, answer.body["type"]) == (422, f"{DOCS}#invalid-request")
    assert answer.body["errors"][0]["field"].startswith("body")


@pytest.mark.parametrize("wrong", ["\N{GRINNING FACE}" * 255, "\xe9", "a b", "\0", "a" * 256])
def test_an_id_only_has_the_letters_of_an_id(shop: Shop, wrong: str) -> None:
    tried = {
        (operation.name, name): shop.api.call(
            operation.method,
            operation.path(**{name: wrong}),
            claims=claims_of("demo-1", *operation.roles),
            body=operation.body,
        )
        for operation in OPERATIONS.values()
        for name in ("invoice_id", "question_id")
        if f"{{{name}}}" in operation.route
    }

    assert len(tried) == 4
    for (_, name), answer in tried.items():
        assert refused(answer) == (422, "invalid-request")
        assert [error["field"] for error in answer.body["errors"]] == [f"path.{name}"]


def test_every_route_starts_with_the_version() -> None:
    assert all(path.startswith("/v1/") for path in app.openapi()["paths"])


def test_operations_are_named_after_their_function() -> None:
    assert app.openapi()["paths"]["/v1/version"]["get"]["operationId"] == "version"


def test_every_operation_has_a_tag_and_a_summary_of_its_own() -> None:
    for operations in app.openapi()["paths"].values():
        for operation in operations.values():
            assert len(operation["tags"]) == 1
            assert operation["summary"] != operation["operationId"].replace("_", " ").title()


def test_an_error_looks_like_the_problem_in_the_openapi_file(api: Api) -> None:
    document = app.openapi()
    problem = document["components"]["schemas"]["Problem"]
    described = {
        operation["responses"]["default"]["content"]["application/problem+json"]["schema"]["$ref"]
        for operations in document["paths"].values()
        for operation in operations.values()
    }

    answer = api.call("GET", "/v1/me")

    assert described == {"#/components/schemas/Problem"}
    assert answer.body.keys() == set(problem["required"])
    assert answer.body["type"] in problem["properties"]["type"]["enum"]


def test_every_post_that_must_not_happen_twice_accepts_an_idempotency_key() -> None:
    safe_to_repeat = {
        "ask_a_person",
        "finish_login",
        "open_portal",
        "preview_change",
        "refresh_login",
        "refresh_session",
        "start_login",
    }

    for operations in app.openapi()["paths"].values():
        if "post" in operations:
            operation = operations["post"]
            names = [each["name"] for each in operation.get("parameters", [])]
            accepts = "Idempotency-Key" in names
            assert accepts == (operation["operationId"] not in safe_to_repeat)


def test_an_unexpected_error_is_logged_and_gives_only_the_request_id(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object) -> None:
        raise ValueError("a secret detail")

    monkeypatch.setattr(type(api.module.app.state.services.store), "customer", fail)

    answer = api.call("GET", "/v1/me", claims=claims_of("demo-1"))

    assert (answer.status, answer.body["type"]) == (500, f"{DOCS}#server-error")
    assert "secret" not in str(answer.body)
    error, answered = api.log
    assert (error["level"], error["problem"]) == ("ERROR", "server-error")
    assert "a secret detail" in error["exception"]
    assert {line["correlation_id"] for line in api.log} == {"request-1"}
    assert (answered["route"], answered["status"]) == ("/v1/me", 500)


def test_an_operator_has_no_customer_page(api: Api) -> None:
    answer = api.call("GET", "/v1/me", claims=claims_of("paul", Role.OPERATOR))

    assert (answer.status, answer.body["type"]) == (403, f"{DOCS}#not-allowed")


def test_an_id_token_is_not_an_access_token(api: Api) -> None:
    claims = claims_of("demo-1") | {"token_use": "id"}

    answer = api.call("GET", "/v1/me", claims=claims)

    assert (answer.status, answer.body["type"]) == (401, f"{DOCS}#login-needed")


def test_every_problem_has_its_own_part_in_the_docs() -> None:
    headings = [line[3:] for line in ERRORS.read_text().splitlines() if line.startswith("## ")]

    assert headings == sorted(KINDS)


def test_every_reason_to_refuse_a_change_is_a_problem() -> None:
    assert set(Refusal) <= KINDS.keys()
