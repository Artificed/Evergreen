import time

import pytest
from http_client import API, Response, request, wait_until


def deliver(headers: dict[str, str]) -> Response:
    body = b'{"id": "evt_smoke_test"}'
    sent = {"Content-Type": "application/json", **headers}
    return request(f"{API}/webhooks/stripe", "POST", sent, body)


@pytest.mark.parametrize(
    "headers",
    [{}, {"Stripe-Signature": f"t={int(time.time())},v1={'0' * 64}"}],
    ids=["missing", "wrong"],
)
def test_a_webhook_without_the_right_signature_is_refused(headers: dict[str, str]) -> None:
    wait_until(lambda: deliver(headers).status == 400)

    response = deliver(headers)

    assert (response.status, response.body) == (400, b"The signature is missing or wrong.")
