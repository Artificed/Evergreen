import json
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from io import StringIO
from types import ModuleType
from typing import Any, Literal

import boto3
import pytest
from lambda_tools import context, load
from moto import mock_aws
from tables import TABLE, create_table

from evergreen.adapters.health_table import HealthTable
from evergreen.domain.health import AlarmState, Day, Health, Objective

type State = Literal["ALARM", "INSUFFICIENT_DATA", "OK"]

NOW = datetime(2026, 12, 24, 10, 15, tzinfo=UTC)
DAY = timedelta(days=1)
FIRST_MIDNIGHT = datetime(2026, 11, 25, tzinfo=UTC)
SPACE = "Evergreen/staging"
OBJECTIVES = {
    "webhooks": {"goal": 0.999, "metric": "WebhooksAnswered", "promise": "Webhooks get a 200"},
    "changes": {"goal": 0.995, "metric": "EventsApplied", "promise": "Changes are fast"},
}
ALARMS = ["evergreen-staging-canary", "evergreen-staging-failures"]


@pytest.fixture
def reporter(monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleType]:
    monkeypatch.setenv("TABLE_NAME", TABLE)
    monkeypatch.setenv("ENVIRONMENT", "staging")
    monkeypatch.setenv("OBJECTIVES", json.dumps(OBJECTIVES))
    monkeypatch.setenv("ALARMS", json.dumps(ALARMS))
    with mock_aws():
        create_table()
        module = load("reporter")
        monkeypatch.setattr(module, "now", lambda: NOW)
        yield module


def count(metric: str, at: datetime, *values: float) -> None:
    boto3.client("cloudwatch").put_metric_data(
        Namespace=SPACE,
        MetricData=[{"MetricName": metric, "Timestamp": at, "Value": value} for value in values],
    )


def make_alarm(name: str, state: State) -> None:
    client = boto3.client("cloudwatch")
    client.put_metric_alarm(
        AlarmName=name,
        AlarmDescription="Something is wrong. Runbook: https://example.com/runbook.md",
        Namespace=SPACE,
        MetricName="Errors",
        Statistic="Sum",
        Period=60,
        EvaluationPeriods=1,
        Threshold=0,
        ComparisonOperator="GreaterThanThreshold",
    )
    client.set_alarm_state(AlarmName=name, StateValue=state, StateReason="A test")


def run(reporter: ModuleType) -> Health:
    reporter.handler({}, context())
    saved = HealthTable(boto3.client("dynamodb"), TABLE).health()
    assert saved
    return saved


def test_every_objective_has_its_days_of_the_last_month(reporter: ModuleType) -> None:
    count("WebhooksAnswered", NOW - timedelta(minutes=5), 1, 1, 0)
    count("WebhooksAnswered", FIRST_MIDNIGHT, 1)
    count("WebhooksAnswered", FIRST_MIDNIGHT - timedelta(minutes=1), 0)
    count("EventsApplied", NOW - DAY, 1, 1)

    health = run(reporter)

    assert health.checked_at == NOW
    assert health.objectives == (
        Objective(
            "webhooks",
            "Webhooks get a 200",
            0.999,
            (Day(date(2026, 11, 25), 1, 1), Day(date(2026, 12, 24), 2, 3)),
        ),
        Objective("changes", "Changes are fast", 0.995, (Day(date(2026, 12, 23), 2, 2),)),
    )


def test_every_alarm_has_its_state_and_its_runbook(reporter: ModuleType) -> None:
    make_alarm("evergreen-staging-canary", "ALARM")
    make_alarm("evergreen-staging-failures", "OK")
    make_alarm("evergreen-pr-12-canary", "ALARM")

    canary, failures = run(reporter).alarms

    assert (canary.name, canary.state) == ("canary", AlarmState.ALARM)
    assert (canary.text, canary.runbook) == (
        "Something is wrong.",
        "https://example.com/runbook.md",
    )
    assert (failures.name, failures.state) == ("failures", AlarmState.OK)


def test_an_alarm_without_data_is_neither_on_nor_fine(reporter: ModuleType) -> None:
    make_alarm("evergreen-staging-canary", "INSUFFICIENT_DATA")

    [canary] = run(reporter).alarms

    assert canary.state is AlarmState.NO_DATA


def test_a_preview_has_nothing_to_report(
    reporter: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(reporter, "OBJECTIVES", {})
    monkeypatch.setattr(reporter, "ALARMS", [])
    make_alarm("evergreen-staging-canary", "ALARM")

    assert run(reporter) == Health(NOW, (), ())


def test_the_log_names_the_alarms_that_are_on(
    reporter: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = StringIO()
    for handler in reporter.logger.handlers:
        monkeypatch.setattr(handler, "stream", output)
    make_alarm("evergreen-staging-canary", "ALARM")
    make_alarm("evergreen-staging-failures", "OK")

    run(reporter)

    line: dict[str, Any] = json.loads(output.getvalue())
    assert (line["message"], line["alarms"]) == ("Saved the health", ["canary"])


def test_the_clock_is_the_real_one(monkeypatch: pytest.MonkeyPatch, reporter: ModuleType) -> None:
    monkeypatch.undo()

    assert abs(reporter.now() - datetime.now(UTC)) < timedelta(seconds=5)


@pytest.mark.parametrize(
    ("good", "total", "used"), [(1000, 1000, 0), (999, 1000, 1), (998, 1000, 2), (0, 0, None)]
)
def test_the_budget_is_used_up_when_the_goal_is_missed(
    good: int, total: int, used: float | None
) -> None:
    objective = Objective("webhooks", "Webhooks get a 200", 0.999, (Day(NOW.date(), good, total),))

    assert objective.budget_used == pytest.approx(used)
