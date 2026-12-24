import json
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from io import StringIO
from threading import Thread
from types import ModuleType
from typing import Any

import pytest
from api_tools import Api
from fake_stripe import FakeStripe
from lambda_tools import context, load
from tables import read_rows
from whole_site import HOOK, SECRET, WholeSite, serve

from evergreen.canary import check

NOON = datetime.now(UTC).replace(hour=12, minute=0, second=0, microsecond=0)
HOUR, MINUTE = timedelta(hours=1), timedelta(minutes=1)
NEARLY_MIDNIGHT = NOON + 12 * HOUR - MINUTE
START, REFRESH, TIME = "/v1/demo/session", "/v1/session/refresh", "/v1/demo/time"


class Canary:
    def __init__(self, module: ModuleType, site: WholeSite, patch: pytest.MonkeyPatch) -> None:
        self.module = module
        self.site = site
        self.patch = patch
        self.output = StringIO()
        for handler in module.logger.handlers:
            patch.setattr(handler, "stream", self.output)
        self.at(NOON)

    def run(self) -> dict[str, Any]:
        self.site.asked.clear()
        answer: dict[str, Any] = self.module.handler({}, context())
        return answer

    def at(self, moment: datetime) -> None:
        moved = replace(self.module.canary, clock=lambda: moment)
        self.patch.setattr(self.module, "canary", moved)

    @property
    def accounts(self) -> int:
        return len(self.site.stripe.customers)

    @property
    def row(self) -> dict[str, Any]:
        [row] = [row for row in read_rows() if row["pk"] == "CANARY"]
        return row

    @property
    def log(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.output.getvalue().splitlines()]


@pytest.fixture
def site(api: Api, stripe: FakeStripe, monkeypatch: pytest.MonkeyPatch) -> Iterator[WholeSite]:
    site = WholeSite(api, stripe, monkeypatch)
    with serve(site) as server:
        Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        address = f"http://127.0.0.1:{server.server_port}"
        monkeypatch.setenv("SITE_URL", address)
        monkeypatch.setenv("WEBHOOK_URL", f"{address}{HOOK}")
        monkeypatch.setenv("STRIPE_IS_CONNECTED", "true")
        yield site
        server.shutdown()


@pytest.fixture
def canary(site: WholeSite, monkeypatch: pytest.MonkeyPatch) -> Canary:
    seconds = [0.0]

    def pause(length: float) -> None:
        seconds[0] += length

    module = load("canary")
    monkeypatch.setattr(check, "sleep", pause)
    monkeypatch.setattr(check, "monotonic", lambda: seconds[0])
    return Canary(module, site, monkeypatch)


def test_the_first_run_does_what_a_new_visitor_does(canary: Canary) -> None:
    checked = canary.run()

    assert checked["seconds"] == 0
    asked = canary.site.asked
    assert asked[:3] == [f"POST {START}", f"POST {TIME}", "GET /v1/timeline"]
    assert asked[-4:] == [
        f"POST {HOOK}",
        f"POST {HOOK}",
        "GET /v1/timeline",
        "GET /v1/access/analytics",
    ]
    types = [entry["event"]["type"] for entry in canary.site.api.table.timeline]
    assert types == ["test_helpers.test_clock.ready", "customer.updated"]
    assert canary.log[-1]["message"] == "Everything works for a visitor"
    assert canary.log[-1]["customer_id"] == checked["customer_id"] == canary.row["customer_id"]


def test_later_runs_come_back_to_the_same_account(canary: Canary) -> None:
    first = canary.run()
    canary.at(NEARLY_MIDNIGHT)

    assert canary.run()["customer_id"] == first["customer_id"]

    assert canary.accounts == 1
    assert canary.site.asked[0] == f"POST {REFRESH}"
    assert f"POST {TIME}" not in canary.site.asked


def test_every_day_starts_with_a_new_account(canary: Canary) -> None:
    canary.at(NEARLY_MIDNIGHT)
    first = canary.run()
    canary.at(NEARLY_MIDNIGHT + MINUTE)

    assert canary.run()["customer_id"] != first["customer_id"]

    assert canary.accounts == 2


def test_a_clock_that_another_visit_already_moves_is_no_error(canary: Canary) -> None:
    canary.site.sends_events = False
    with pytest.raises(check.CanaryError, match="the skipped day"):
        canary.run()

    canary.site.sends_events = True
    canary.run()

    assert canary.row["heard_from_stripe"]
    assert canary.accounts == 1


def test_a_visit_keeps_the_cookie_of_another_one(canary: Canary) -> None:
    canary.run()
    accounts = canary.module.canary.accounts
    old = accounts.last()
    accounts.save(replace(old, cookies={"session": "newer"}, heard_from_stripe=False))

    accounts.note_stripe(old)
    accounts.note_stripe(replace(old, customer_id="demo-of-yesterday", cookies={}))

    kept = replace(old, cookies={"session": "newer"}, heard_from_stripe=True)
    assert accounts.last() == kept


def test_a_lost_session_only_costs_one_account_an_hour(canary: Canary) -> None:
    canary.run()
    canary.site.sessions.clear()

    with pytest.raises(check.CanaryError, match="already over"):
        canary.run()
    assert canary.accounts == 1

    canary.at(NOON + HOUR)
    canary.run()
    assert canary.accounts == 2


def test_an_account_is_kept_when_a_later_step_fails(canary: Canary) -> None:
    canary.site.broken[HOOK] = (500, "Try again later", [])

    for _ in range(3):
        with pytest.raises(Exception, match="POST /webhooks/stripe answered with 500"):
            canary.run()

    assert canary.accounts == 1


def test_an_event_that_is_not_applied_in_a_minute_is_an_error(canary: Canary) -> None:
    canary.run()
    canary.site.applies_events = False

    with pytest.raises(check.CanaryError, match="An event wasn't applied within 60 seconds"):
        canary.run()

    assert canary.site.asked.count("GET /v1/timeline") == 60
    assert canary.site.waiting == 1


def test_silence_from_stripe_is_an_error_until_its_event_comes(canary: Canary) -> None:
    canary.site.sends_events = False

    with pytest.raises(check.CanaryError, match="Stripe's event about the skipped day"):
        canary.run()
    assert not canary.row["heard_from_stripe"]

    canary.site.move_clocks()
    canary.site.sends_events = True
    canary.run()
    assert canary.row["heard_from_stripe"]
    assert canary.accounts == 1


def test_an_environment_without_stripes_events_does_not_wait_for_them(
    site: WholeSite, canary: Canary, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STRIPE_IS_CONNECTED", "false")
    site.sends_events = False

    Canary(load("canary"), site, monkeypatch).run()

    assert f"POST {TIME}" not in canary.site.asked


@pytest.mark.parametrize(
    ("path", "reply", "error"),
    [
        (
            "/v1/access/analytics",
            {"feature": "analytics", "allowed": True, "read_only": False},
            "A free account can use something",
        ),
        ("/v1/access/analytics", None, "GET /v1/access/analytics answered with 503: null"),
    ],
)
def test_a_wrong_access_is_an_error(
    canary: Canary, path: str, reply: dict[str, Any] | None, error: str
) -> None:
    canary.site.broken[path] = (200 if reply else 503, json.dumps(reply), [])

    with pytest.raises(Exception, match=error):
        canary.run()


def test_an_event_that_is_applied_twice_is_an_error(canary: Canary) -> None:
    canary.run()
    site = canary.module.canary.site
    ask = site.ask

    def twice(method: str, path: str, token: str) -> Any:  # noqa: ANN401
        answer = ask(method, path, token)
        return {"items": answer["items"] * 2} if path == "/v1/timeline" else answer

    canary.patch.setattr(type(site), "ask", lambda _, *asked: twice(*asked))

    with pytest.raises(check.CanaryError, match="applied 2 times"):
        canary.run()


def test_the_session_stays_out_of_the_logs(canary: Canary) -> None:
    canary.run()
    canary.site.broken["/v1/timeline"] = (500, "no", [])
    with pytest.raises(Exception, match="500"):
        canary.run()

    written = canary.output.getvalue()
    [refresh] = canary.site.sessions
    assert refresh in canary.row["cookies"].values()
    for secret in (SECRET, refresh, "Bearer", "eyJ"):
        assert secret not in written
    assert canary.log[-1]["level"] == "ERROR"


def test_the_row_ends_with_the_account(canary: Canary) -> None:
    canary.at(canary.module.now())
    canary.run()

    ends = datetime.fromtimestamp(int(canary.row["expires_at"]), UTC)
    assert abs(ends - datetime.now(UTC) - 24 * HOUR) < timedelta(seconds=10)
