from datetime import UTC, date, datetime, timedelta
from typing import Any

import boto3
import pytest
from api_tools import Api, Call, claims_of
from tables import TABLE

from evergreen.adapters.comparison_table import ComparisonTable
from evergreen.adapters.health_table import HealthTable
from evergreen.api.auth import Role
from evergreen.domain.health import Alarm, AlarmState, Day, Health, Objective
from evergreen.domain.reconciliation import Difference, Report

EVERYBODY = Call("GET", "/v1/health")
OPERATOR = Call("GET", "/v1/admin/health", claims=claims_of("paul", Role.OPERATOR))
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


def look(api: Api, call: Call = OPERATOR) -> dict[str, Any]:
    answer = api.send(call)
    assert answer.status == 200, answer.body
    body: dict[str, Any] = answer.body
    return body


def compare(*differences: Difference, failed: tuple[str, ...] = (), minute: int = 0) -> None:
    started_at = CHECKED + timedelta(minutes=minute)
    report = Report(started_at, started_at + timedelta(seconds=40), 12, differences, failed)
    ComparisonTable(boto3.client("dynamodb"), TABLE).note(report)


@pytest.mark.parametrize("call", [EVERYBODY, OPERATOR], ids=["everybody", "operator"])
def test_the_health_is_empty_before_the_first_check(api: Api, call: Call) -> None:
    assert look(api, call) == {
        "checked_at": None,
        "objectives": [],
        "alarms": [],
        "comparison": None,
    }


@pytest.mark.parametrize("call", [EVERYBODY, OPERATOR], ids=["everybody", "operator"])
def test_everybody_sees_the_objectives_and_the_alarms(api: Api, call: Call) -> None:
    HealthTable(boto3.client("dynamodb"), TABLE).save(SAVED)

    health = look(api, call)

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


def test_everybody_else_only_sees_how_many_were_different(api: Api) -> None:
    compare(Difference("demo-1", ("plan",)), Difference("demo-2", ("seats",)), failed=("demo-3",))

    comparison = look(api, EVERYBODY)["comparison"]

    assert (comparison["corrected"], comparison["failed"]) == (2, 1)
    assert comparison["accounts"] == []
