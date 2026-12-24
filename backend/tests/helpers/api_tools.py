import asyncio
import json
import os
from base64 import b64encode, urlsafe_b64decode
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from hashlib import sha256
from io import StringIO
from types import ModuleType
from typing import Any
from uuid import uuid4

import boto3
import pytest
from boto3.dynamodb.types import TypeDeserializer
from fake_stripe import FakeStripe
from lambda_tools import context, load
from move_tasks import MoveTasks
from tables import TABLE, Table, create_table

ANSWERS = "evergreen-test-idempotency"
KEY = "rk_test_only_for_tests_7xQz"
STRIPE_KEY = "/evergreen/test/stripe/api-key"
VISITOR_SECRET = "/evergreen/test/visitor-secret"  # noqa: S105
VISITOR = "192.0.2.1"
LOGIN_URL = "https://login.example.com"
OPERATOR_CLIENT = "the-client-of-operators"
OPERATOR_PAGE = "https://evergreen.example.com/operator"
CLOUDFRONT = "198.51.100.7"
SITE_SECRETS = ("the first secret", "the second secret")


@dataclass(frozen=True)
class Answer:
    status: int
    headers: dict[str, str]
    body: Any
    cookies: list[str]


def save_parameter(name: str, value: str) -> None:
    boto3.client("ssm").put_parameter(Name=name, Value=value, Type="SecureString", Overwrite=True)


def create_answers() -> None:
    boto3.client("dynamodb").create_table(
        TableName=ANSWERS,
        BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}],
    )


def saved_answers() -> list[dict[str, Any]]:
    read = TypeDeserializer().deserialize
    rows = boto3.client("dynamodb").scan(TableName=ANSWERS)["Items"]
    return [{name: read(value) for name, value in row.items()} for row in rows]


def create_users() -> dict[str, str]:
    cognito = boto3.client("cognito-idp")
    pool = cognito.create_user_pool(PoolName="evergreen-test-users")["UserPool"]["Id"]
    for group in ("guest", "operator"):
        cognito.create_group(UserPoolId=pool, GroupName=group)
    client = cognito.create_user_pool_client(
        UserPoolId=pool,
        ClientName="page",
        ExplicitAuthFlows=["ALLOW_ADMIN_USER_PASSWORD_AUTH"],
    )
    return {
        "USER_POOL_ID": pool,
        "USER_POOL_CLIENT_ID": client["UserPoolClient"]["ClientId"],
    }


def create_events_queue() -> dict[str, str]:
    sqs = boto3.client("sqs")
    dead, queue, questions = (
        sqs.create_queue(QueueName=f"evergreen-test-{name}.fifo", Attributes={"FifoQueue": "true"})
        for name in ("dead", "events", "questions")
    )
    dead_arn, queue_arn = (
        sqs.get_queue_attributes(QueueUrl=each["QueueUrl"], AttributeNames=["QueueArn"])
        for each in (dead, queue)
    )
    return {
        "QUEUE_URL": queue["QueueUrl"],
        "QUEUE_ARN": queue_arn["Attributes"]["QueueArn"],
        "QUESTIONS_URL": questions["QueueUrl"],
        "DEAD_LETTERS_URL": dead["QueueUrl"],
        "DEAD_LETTERS_ARN": dead_arn["Attributes"]["QueueArn"],
    }


def create_late_payments() -> str:
    definition = {"StartAt": "Done", "States": {"Done": {"Type": "Succeed"}}}
    created = boto3.client("stepfunctions").create_state_machine(
        name="evergreen-test-late-payments",
        definition=json.dumps(definition),
        roleArn="arn:aws:iam::123456789012:role/evergreen-test-late-payments",
    )
    return created["stateMachineArn"]


def hash_of(secret: str) -> str:
    return sha256(secret.encode()).hexdigest()


def environment_of_the_api() -> dict[str, str]:
    create_table()
    create_answers()
    save_parameter(STRIPE_KEY, KEY)
    save_parameter(VISITOR_SECRET, "only for tests")
    return {
        "TABLE_NAME": TABLE,
        "IDEMPOTENCY_TABLE_NAME": ANSWERS,
        "STRIPE_KEY_PARAMETER": STRIPE_KEY,
        "VISITOR_SECRET_PARAMETER": VISITOR_SECRET,
        "PAGE_URL": "https://evergreen.example.com",
        "LOGIN_URL": LOGIN_URL,
        "OPERATOR_CLIENT_ID": OPERATOR_CLIENT,
        "OPERATOR_PAGE_URL": OPERATOR_PAGE,
        "LATE_PAYMENTS_ARN": create_late_payments(),
        "ORIGIN_SECRET_HASHES": ",".join(hash_of(secret) for secret in SITE_SECRETS),
        **create_events_queue(),
        **create_users(),
    }


def as_api_gateway(claim: object) -> str:
    return f"[{' '.join(claim)}]" if isinstance(claim, list) else str(claim)


def claims_in(token: str) -> dict[str, str]:
    payload = token.split(".")[1]
    claims = json.loads(urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    return {name: as_api_gateway(claim) for name, claim in claims.items()}


def claims_of(username: str, group: str = "guest") -> dict[str, str]:
    return {
        "username": username,
        "cognito:groups": f"[{group}]",
        "amr": "[mfa otp pwd]" if group == "operator" else "[pwd]",
        "token_use": "access",
    }


@dataclass(frozen=True)
class Call:
    method: str
    path: str
    body: Any = None
    claims: dict[str, str] | None = None
    headers: dict[str, str] = field(default_factory=dict)
    query: str = ""
    cookies: list[str] = field(default_factory=list)
    address: str = VISITOR
    secret: str = SITE_SECRETS[0]
    raw: bytes | None = None

    @property
    def text(self) -> str | None:
        if self.raw is not None:
            return b64encode(self.raw).decode()
        return None if self.body is None else json.dumps(self.body)

    @property
    def event(self) -> dict[str, Any]:
        route = f"{self.method} {self.path}"
        authorizer = {"jwt": {"claims": self.claims, "scopes": None}}
        return {
            "version": "2.0",
            "routeKey": route,
            "rawPath": self.path,
            "rawQueryString": self.query,
            "cookies": self.cookies,
            "headers": {
                "host": "abc.execute-api.us-east-1.amazonaws.com",
                "content-type": "application/json",
                **self.headers,
                "x-origin-secret": self.secret,
                "x-visitor-address": self.address,
            },
            "requestContext": {
                **({"authorizer": authorizer} if self.claims else {}),
                "http": {
                    "method": self.method,
                    "path": self.path,
                    "protocol": "HTTP/1.1",
                    "sourceIp": CLOUDFRONT,
                    "userAgent": "pytest",
                },
                "requestId": "request-1",
                "routeKey": route,
                "stage": "$default",
            },
            "body": self.text,
            "isBase64Encoded": self.raw is not None,
        }


class Api:
    def __init__(self, stripe: FakeStripe, patch: pytest.MonkeyPatch) -> None:
        self.stripe = stripe
        self.dead, self.queue = os.environ["DEAD_LETTERS_URL"], os.environ["QUEUE_URL"]
        self.moves = MoveTasks(patch, self.dead, self.queue)
        self.output = StringIO()
        self.module: ModuleType = load("api")
        self.table = Table()

    @property
    def log(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.output.getvalue().splitlines()]

    def send(self, call: Call, run: Any = None) -> Answer:  # noqa: ANN401
        answer = self.module.handler(call.event, run or context())
        return Answer(
            answer["statusCode"],
            answer["headers"],
            json.loads(answer["body"] or "null"),
            answer.get("cookies", []),
        )

    def call(self, method: str, path: str, **more: Any) -> Answer:  # noqa: ANN401
        return self.send(Call(method, path, **more))

    def together(self, *calls: Call) -> list[Answer]:
        def send(call: Call) -> Answer:
            asyncio.set_event_loop(asyncio.new_event_loop())
            return self.send(call)

        with ThreadPoolExecutor(len(calls)) as pool:
            return list(pool.map(send, calls))

    def start_demo(self, address: str = VISITOR, key: str | None = None) -> Answer:
        headers = {"idempotency-key": key} if key else {}
        return self.call("POST", "/v1/demo/session", headers=headers, address=address)


def new_key() -> str:
    return str(uuid4())
