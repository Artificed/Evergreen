import json
from collections.abc import Callable
from time import time

import requests
from stripe import WebhookSignature

from evergreen.adapters.site import CONNECT_SECONDS, NAME, READ_SECONDS, check
from evergreen.domain.records import Record


class SignedEvents:
    def __init__(self, url: str, secret: Callable[[], str]) -> None:
        self._url = url
        self._secret = secret

    def deliver(self, event: Record) -> None:
        body = json.dumps(event)
        signature = WebhookSignature.generate_signature_header(body, self._secret(), int(time()))
        check(
            requests.post(
                self._url,
                data=body.encode(),
                headers={
                    **NAME,
                    "Content-Type": "application/json",
                    "Stripe-Signature": signature,
                },
                timeout=(CONNECT_SECONDS, READ_SECONDS),
                allow_redirects=False,
            )
        )
