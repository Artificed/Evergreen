from datetime import UTC, date, datetime, timedelta
from typing import Any

import boto3
import pytest
from api_tools import Api, claims_of
from saved_customers import NOW, make_customer
from tables import TABLE

from evergreen.adapters.comparison_table import ComparisonTable
from evergreen.adapters.health_table import HealthTable
from evergreen.api.auth import Role
from evergreen.domain.health import Alarm, AlarmState, Day, Health, Objective
from evergreen.domain.reconciliation import Difference, Report

HEALTH = "/v1/admin/health"
OPERATOR = claims_of("paul", Role.OPERATOR)
VISITOR = claims_of("demo-1")
RUNBOOK = "https://example.com/runbook.md"
CHECKED = datetime(2026, 12, 24, 3, 15, tzinfo=UTC)
SAVED = Health(
    checked_at=CHECKED,
    objectives=(
        Objective(
            "webhooks",
            "99.9% of the valid webhooks get a 200",
            0.999,
            (Day(date(2026, 12, 22), 995, 995), Day(date(2026, 12, 23), 1003, 1005)),
        ),
        Objective("access", "99% of the access checks are fast", 0.99),
    ),
    alarms=(Alarm("canary", AlarmState.ALARM, CHECKED, "The canary failed.", RUNBOOK),),
)


@pytest.fixture(autouse=True)
def visitor(api: Api) -> None:
    api.table.register(make_customer(1), NOW)


def look(api: Api, claims: dict[str, str] = OPERATOR) -> dict[str, Any]:
    answer = api.call("GET", HEALTH, claims=claims)
    assert answer.status == 200, answer.body
    body: dict[str, Any] = answer.body
    return body


def compare(*differences: Difference, failed: tuple[str, ...] = (), minute: int = 0) -> None:
    started_at = CHECKED + timedelta(minutes=minute)
    report = Report(started_at, started_at + timedelta(seconds=40), 12, differences, failed)
    ComparisonTable(boto3.client("dynamodb"), TABLE).note(report)


@pytest.mark.parametrize("claims", [OPERATOR, VISITOR], ids=["operator", "visitor"])
def test_there_is_nothing_to_see_before_the_first_check(api: Api, claims: dict[str, str]) -> None:
    assert look(api, claims) == {
        "checked_at": None,
        "objectives": [],
        "alarms": [],
        "comparison": None,
    }


@pytest.mark.parametrize("claims", [OPERATOR, VISITOR], ids=["operator", "visitor"])
def test_everybody_sees_the_objectives_and_the_alarms(api: Api, claims: dict[str, str]) -> None:
    HealthTable(boto3.client("dynamodb"), TABLE).save(SAVED)

    health = look(api, claims)

    webhooks, access = health["objectives"]
    assert health["checked_at"] == "2026-12-24T03:15:00Z"
    assert webhooks == {
        "name": "webhooks",
        "promise": "99.9% of the valid webhooks get a 200",
        "goal": 0.999,
        "good": 1998,
        "total": 2000,
        "budget_used": pytest.approx(1),
        "days": [
            {"day": "2026-12-22", "good": 995, "total": 995},
            {"day": "2026-12-23", "good": 1003, "total": 1005},
        ],
    }
    assert (access["total"], access["budget_used"], access["days"]) == (0, None, [])
    assert health["alarms"] == [
        {
            "name": "canary",
            "state": "alarm",
            "since": "2026-12-24T03:15:00Z",
            "text": "The canary failed.",
            "runbook": RUNBOOK,
        }
    ]


def test_an_operator_sees_every_account_that_was_different(api: Api) -> None:
    compare(Difference("demo-1", ("plan",)))
    compare(Difference("demo-1", ("plan", "seats")), failed=("demo-2",), minute=1)

    assert look(api)["comparison"] == {
        "started_at": "2026-12-24T03:16:00Z",
        "finished_at": "2026-12-24T03:16:40Z",
        "compared": 12,
        "corrected": 1,
        "failed": 1,
        "accounts": [
            {"customer_id": "demo-1", "fields": ["plan", "seats"]},
            {"customer_id": "demo-2", "fields": []},
        ],
    }


def test_a_visitor_only_sees_its_own_account_and_the_numbers(api: Api) -> None:
    compare(Difference("demo-1", ("plan",)), Difference("demo-2", ("seats",)), failed=("demo-3",))

    comparison = look(api, VISITOR)["comparison"]

    assert (comparison["corrected"], comparison["failed"]) == (2, 1)
    assert comparison["accounts"] == [{"customer_id": "demo-1", "fields": ["plan"]}]


def test_nobody_sees_the_health_without_a_login(api: Api) -> None:
    assert api.call("GET", HEALTH).status == 401
