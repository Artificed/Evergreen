import time

import pytest
from http_client import API, request, wait_until
from requests import Response


def deliver(headers: dict[str, str]) -> Response:
    return request("POST", f"{API}/webhooks/stripe", json={"id": "evt_smoke_test"}, headers=headers)


@pytest.mark.parametrize(
    "headers",
    [{}, {"Stripe-Signature": f"t={int(time.time())},v1={'0' * 64}"}],
    ids=["missing", "wrong"],
)
def test_a_webhook_without_the_right_signature_is_refused(headers: dict[str, str]) -> None:
    wait_until(lambda: deliver(headers).status_code == 400)

    response = deliver(headers)

    assert (response.status_code, response.text) == (400, "The signature is missing or wrong.")
