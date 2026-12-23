import time

import pytest
from asking import API, Answer, ask, wait_for


def deliver(headers: dict[str, str]) -> Answer:
    body = b'{"id": "evt_smoke_test"}'
    sent = {"Content-Type": "application/json", **headers}
    return ask(f"{API}/webhooks/stripe", "POST", sent, body)


@pytest.mark.parametrize(
    "headers",
    [{}, {"Stripe-Signature": f"t={int(time.time())},v1={'0' * 64}"}],
    ids=["missing", "wrong"],
)
def test_a_webhook_without_the_right_signature_is_refused(headers: dict[str, str]) -> None:
    wait_for(lambda: deliver(headers).status == 400)

    answer = deliver(headers)

    assert (answer.status, answer.body) == (400, b"The signature is missing or wrong.")
