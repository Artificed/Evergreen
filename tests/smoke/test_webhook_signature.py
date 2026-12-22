import os
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

REFUSED = (400, "The signature is missing or wrong.")


def deliver(headers: dict[str, str]) -> tuple[int, str]:
    request = Request(  # noqa: S310
        f"{os.environ['BASE_URL']}/webhooks/stripe",
        data=b'{"id": "evt_smoke_test"}',
        headers={"Content-Type": "application/json", **headers},
    )
    try:
        with urlopen(request, timeout=10) as response:  # noqa: S310
            return response.status, response.read().decode()
    except HTTPError as error:
        return error.code, error.read().decode()


@pytest.mark.parametrize(
    "headers",
    [{}, {"Stripe-Signature": f"t={int(time.time())},v1={'0' * 64}"}],
    ids=["missing", "wrong"],
)
def test_a_webhook_without_the_right_signature_is_refused(headers: dict[str, str]) -> None:
    deadline = time.monotonic() + 60
    answer = deliver(headers)
    while answer != REFUSED and time.monotonic() < deadline:
        time.sleep(1)
        answer = deliver(headers)
    assert answer == REFUSED
