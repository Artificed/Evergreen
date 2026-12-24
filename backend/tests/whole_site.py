import asyncio
import json
import os
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from uuid import uuid4

import boto3
import pytest
from api_tools import Api, Call, claims_in, save_parameter
from fake_stripe import FakeStripe
from lambda_tools import context, from_queue, load, remove, take
from stripe import WebhookSignature

from evergreen.adapters.cognito_users import SessionOverError, Tokens

SECRET = "whsec_only_for_tests"  # noqa: S105
SECRET_NAME = "/evergreen/test/stripe/webhook-secret"  # noqa: S105
HOOK = "/webhooks/stripe"

type Reply = tuple[int, str, list[str]]


class WholeSite:
    def __init__(self, api: Api, stripe: FakeStripe, patch: pytest.MonkeyPatch) -> None:
        self.api = api
        self.stripe = stripe
        self.asked: list[str] = []
        self.sessions: dict[str, str] = {}
        self.broken: dict[str, Reply] = {}
        self.sends_events = True
        self.applies_events = True
        save_parameter(SECRET_NAME, SECRET)
        patch.setenv("STRIPE_WEBHOOK_SECRET_PARAMETER", SECRET_NAME)
        patch.setenv("MOST_TRIES", "3")
        self.webhook, self.processor = load("webhook"), load("processor")
        self.queue = os.environ["QUEUE_URL"]
        self.users = api.module.app.state.services.users
        self.sign_in: Callable[[str], Tokens] = self.users.sign_in
        patch.setattr(type(self.users), "sign_in", lambda _, customer: self.log_in(customer))
        patch.setattr(type(self.users), "refresh", lambda _, token: self.refresh(token))

    def log_in(self, customer_id: str) -> Tokens:
        tokens = self.sign_in(customer_id)
        refresh = f"{uuid4()}.{uuid4()}"
        self.sessions[refresh] = customer_id
        return Tokens(tokens.access, refresh, tokens.expires_in)

    def refresh(self, token: str) -> Tokens:
        if token not in self.sessions:
            raise SessionOverError
        return self.log_in(self.sessions.pop(token))

    def reply(self, method: str, path: str, headers: Any, body: str) -> Reply:  # noqa: ANN401
        self.asked.append(f"{method} {path}")
        if path in self.broken:
            return self.broken[path]
        if path == HOOK:
            return self.receive(headers["stripe-signature"], body)
        if path == "/v1/timeline" and self.applies_events:
            self.process()
        token = (headers["authorization"] or "").removeprefix("Bearer ")
        answer = self.api.send(
            Call(
                method,
                path,
                body=json.loads(body or "null"),
                claims=claims_in(token) if token else None,
                cookies=[each for each in (headers["cookie"] or "").split("; ") if each],
            )
        )
        if path == "/v1/demo/time" and self.sends_events:
            self.move_clocks()
        return answer.status, json.dumps(answer.body), answer.cookies

    def receive(self, signature: str, body: str) -> Reply:
        request = {"headers": {"stripe-signature": signature}, "body": body, "requestContext": {}}
        answer = self.webhook.handler(request, context())
        return answer["statusCode"], answer["body"], []

    def move_clocks(self) -> None:
        moving = [id_ for id_, row in self.stripe.clocks.items() if row["status"] == "advancing"]
        for clock_id in moving:
            self.stripe.arrive(clock_id)
            event = {
                "id": f"evt_{uuid4().hex}",
                "object": "event",
                "type": "test_helpers.test_clock.ready",
                "api_version": "2026-11-18.endive",
                "created": int(time.time()),
                "livemode": False,
                "data": {"object": {"id": clock_id, "object": "test_helpers.test_clock"}},
            }
            body = json.dumps(event)
            signature = WebhookSignature.generate_signature_header(body, SECRET)
            assert self.receive(signature, body)[0] == 200

    def process(self) -> None:
        while messages := take(self.queue):
            assert self.processor.handler(from_queue(messages), context()) == {
                "batchItemFailures": []
            }
            for message in messages:
                remove(self.queue, message)

    @property
    def waiting(self) -> int:
        read = boto3.client("sqs").get_queue_attributes(
            QueueUrl=self.queue, AttributeNames=["ApproximateNumberOfMessages"]
        )
        return int(read["Attributes"]["ApproximateNumberOfMessages"])


def serve(site: WholeSite) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            asyncio.set_event_loop(asyncio.new_event_loop())
            body = self.rfile.read(int(self.headers["content-length"] or 0)).decode()
            status, text, cookies = site.reply(self.command, self.path, self.headers, body)
            self.send_response(status)
            self.send_header("content-length", str(len(text.encode())))
            for cookie in cookies:
                self.send_header("set-cookie", cookie)
            self.end_headers()
            self.wfile.write(text.encode())

        def do_POST(self) -> None:
            self.do_GET()

        def log_message(self, *_: object) -> None:
            pass

    return ThreadingHTTPServer(("127.0.0.1", 0), Handler)
