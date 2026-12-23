import json
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from io import StringIO
from types import ModuleType
from typing import Any

import boto3
import pytest
from api_tools import KEY, STRIPE_KEY, create_users, save_parameter
from fake_stripe import Asked, FakeStripe, RefusedError
from lambda_tools import context, load
from moto import mock_aws
from moto.cognitoidp.models import cognitoidp_backends

from evergreen.adapters import stripe_key
from evergreen.adapters.stripe_api import NotASandboxKeyError

HOUR = 3600
OLD, NEW = 25.1 * HOUR, 24.9 * HOUR


class Cleanup:
    def __init__(self, stripe: FakeStripe, pool: str) -> None:
        self.stripe = stripe
        self.pool = pool
        self.output = StringIO()
        self.module: ModuleType = load("cleanup")

    def run(self) -> None:
        self.module.handler({}, context())

    def add_clock(self, name: str, age: float) -> str:
        fields = {"name": name, "frozen_time": int(time.time())}
        clock = self.stripe.add(self.stripe.clocks, "clock", "test_helpers.test_clock", fields)
        clock["created"] -= int(age)
        clock_id: str = clock["id"]
        return clock_id

    def add_user(self, name: str, age: float) -> None:
        boto3.client("cognito-idp").admin_create_user(
            UserPoolId=self.pool, Username=name, MessageAction="SUPPRESS"
        )
        pool = cognitoidp_backends["123456789012"]["us-east-1"].user_pools[self.pool]
        pool.users[name].create_date -= timedelta(seconds=age)

    @property
    def users(self) -> set[str]:
        pages = boto3.client("cognito-idp").get_paginator("list_users")
        found = pages.paginate(UserPoolId=self.pool)
        return {user["Username"] for page in found for user in page["Users"]}

    @property
    def log(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.output.getvalue().splitlines()]


@pytest.fixture
def cleanup(stripe: FakeStripe, monkeypatch: pytest.MonkeyPatch) -> Iterator[Cleanup]:
    monkeypatch.setattr(stripe_key, "RequestsClient", lambda **_: stripe)
    stripe_key.client_for.cache_clear()
    with mock_aws():
        save_parameter(STRIPE_KEY, KEY)
        pool = create_users()["USER_POOL_ID"]
        monkeypatch.setenv("USER_POOL_ID", pool)
        monkeypatch.setenv("STRIPE_KEY_PARAMETER", STRIPE_KEY)
        cleanup = Cleanup(stripe, pool)
        for handler in cleanup.module.logger.handlers:
            monkeypatch.setattr(handler, "stream", cleanup.output)
        yield cleanup
    stripe_key.client_for.cache_clear()


def test_expired_demo_accounts_leave_nothing_behind(cleanup: Cleanup) -> None:
    cleanup.add_clock("evergreen/test/demo-old", OLD)
    cleanup.add_user("demo-old", OLD)
    new = cleanup.add_clock("evergreen/test/demo-new", NEW)
    cleanup.add_user("demo-new", NEW)

    cleanup.run()

    assert cleanup.stripe.clocks.keys() == {new}
    assert cleanup.users == {"demo-new"}
    lines = [(line["kind"], line["deleted"], line["failed"]) for line in cleanup.log]
    assert lines == [("clocks", 1, 0), ("guests", 1, 0)]


def test_everything_else_stays(cleanup: Cleanup) -> None:
    others = {
        cleanup.add_clock(name, 100 * OLD)
        for name in ("evergreen/staging/demo-1", "evergreen/test-2/demo-1", "My own test", "")
    }
    cleanup.add_user("paul", 100 * OLD)

    cleanup.run()

    assert cleanup.stripe.clocks.keys() == others
    assert cleanup.users == {"paul"}


def test_there_can_be_more_than_a_page(cleanup: Cleanup) -> None:
    for number in range(70):
        cleanup.add_user(f"demo-{number}", OLD)

    cleanup.run()

    assert cleanup.users == set()


def test_what_is_gone_already_is_fine(cleanup: Cleanup, monkeypatch: pytest.MonkeyPatch) -> None:
    for leftovers in cleanup.module.LEFTOVERS.values():
        monkeypatch.setattr(leftovers, "before", lambda _: ["clock_gone"])

    cleanup.run()

    assert [line["deleted"] for line in cleanup.log] == [1, 1]


def test_one_failure_does_not_stop_the_rest(cleanup: Cleanup) -> None:
    stuck = cleanup.add_clock("evergreen/test/demo-1", OLD)
    cleanup.add_clock("evergreen/test/demo-2", OLD)
    cleanup.add_user("demo-1", OLD)

    def refuse(asked: Asked) -> None:
        if asked.path.endswith(stuck):
            raise RefusedError(400, message="The clock is moving")

    cleanup.stripe.before = refuse

    with pytest.raises(cleanup.module.CleanupError):
        cleanup.run()

    assert cleanup.stripe.clocks.keys() == {stuck}
    assert cleanup.users == set()
    assert "StripeFailedError: InvalidRequestError 400 req_fake" in cleanup.log[0]["exception"]
    assert stuck not in cleanup.output.getvalue()


def test_a_stripe_that_is_down_does_not_keep_the_users(cleanup: Cleanup) -> None:
    cleanup.add_user("demo-1", OLD)

    def refuse(_: Asked) -> None:
        raise RefusedError(500)

    cleanup.stripe.before = refuse

    with pytest.raises(cleanup.module.CleanupError):
        cleanup.run()

    assert cleanup.users == set()


def test_users_are_deleted_even_before_there_is_a_stripe_key(cleanup: Cleanup) -> None:
    save_parameter(STRIPE_KEY, "not saved yet")
    cleanup.module = load("cleanup")
    cleanup.add_user("demo-1", OLD)

    cleanup.run()

    assert cleanup.users == set()
    assert cleanup.stripe.asked == []


def test_the_cleanup_refuses_a_live_key(cleanup: Cleanup) -> None:
    save_parameter(STRIPE_KEY, "rk_live_1")

    with pytest.raises(NotASandboxKeyError):
        load("cleanup")
    assert cleanup.stripe.asked == []


def test_the_clock_is_the_real_time(cleanup: Cleanup) -> None:
    assert abs(cleanup.module.now() - datetime.now(UTC)) < timedelta(seconds=5)
