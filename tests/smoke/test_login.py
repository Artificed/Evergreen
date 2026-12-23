import pytest
from asking import PAGE, ask, wait_for


@pytest.mark.parametrize(
    "headers", [{}, {"Authorization": "Bearer made.up.token"}], ids=["missing", "made-up"]
)
@pytest.mark.parametrize(("method", "path"), [("GET", "/v1/me"), ("POST", "/v1/checkout")])
def test_api_gateway_refuses_a_request_without_a_good_token(
    method: str, path: str, headers: dict[str, str]
) -> None:
    wait_for(lambda: ask(f"{PAGE}{path}", method, headers).status == 401)

    answer = ask(f"{PAGE}{path}", method, headers)

    assert (answer.status, answer.json) == (401, {"message": "Unauthorized"})
