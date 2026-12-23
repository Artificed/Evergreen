import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, timezone

import boto3
import pytest
from moto import mock_aws

from evergreen.adapters.scheduler import WakeUpSchedules
from evergreen.domain.late_payments import Step, Wait

GROUP = "evergreen-test-wake-ups"
WATCHER = "arn:aws:lambda:us-east-1:123456789012:function:evergreen-test-watcher"
ROLE = "arn:aws:iam::123456789012:role/evergreen-test-wake-ups"
FAILURES = "arn:aws:sqs:us-east-1:123456789012:evergreen-test-failures"
NOW = datetime(2026, 12, 22, 10, 30, 15, 500, tzinfo=UTC)
WAIT = Wait("customer-1", "in_2", Step.REMINDER, "token-1")


@pytest.fixture
def schedules() -> Iterator[WakeUpSchedules]:
    with mock_aws():
        client = boto3.client("scheduler")
        client.create_schedule_group(Name=GROUP)
        yield WakeUpSchedules(
            client, group=GROUP, watcher_arn=WATCHER, role_arn=ROLE, failures_arn=FAILURES
        )


def saved_time() -> str:
    schedule = boto3.client("scheduler").get_schedule(GroupName=GROUP, Name="in_2-reminder")
    return schedule["ScheduleExpression"]


def test_a_wait_gets_a_schedule_that_calls_the_watcher_once(schedules: WakeUpSchedules) -> None:
    schedules.wake_up(WAIT, NOW + timedelta(days=3), NOW)

    schedule = boto3.client("scheduler").get_schedule(GroupName=GROUP, Name="in_2-reminder")
    target = schedule["Target"]
    assert schedule["ScheduleExpression"] == "at(2026-12-25T10:31:00)"
    assert schedule["ScheduleExpressionTimezone"] == "UTC"
    assert schedule["ActionAfterCompletion"] == "DELETE"
    assert (target["Arn"], target["RoleArn"]) == (WATCHER, ROLE)
    assert target["DeadLetterConfig"] == {"Arn": FAILURES}
    assert json.loads(target["Input"]) == {
        "detail": {"id": "in_2-reminder", "customer_id": "customer-1"}
    }


@pytest.mark.parametrize(
    ("due", "expected"),
    [
        (datetime(2026, 12, 25, 10, 31, tzinfo=UTC), "at(2026-12-25T10:31:00)"),
        (datetime(2026, 12, 25, 10, 31, 0, 1, tzinfo=UTC), "at(2026-12-25T10:32:00)"),
        (datetime(2026, 12, 25, 23, 59, 30, tzinfo=UTC), "at(2026-12-26T00:00:00)"),
        (
            datetime(2026, 12, 26, 1, 0, tzinfo=timezone(timedelta(hours=8))),
            "at(2026-12-25T17:00:00)",
        ),
        (NOW - timedelta(days=1), "at(2026-12-22T10:32:00)"),
        (NOW + timedelta(seconds=1), "at(2026-12-22T10:32:00)"),
    ],
    ids=["full minute", "just after it", "midnight", "another time zone", "past", "too soon"],
)
def test_a_schedule_never_comes_before_the_step_is_due(
    schedules: WakeUpSchedules, due: datetime, expected: str
) -> None:
    schedules.wake_up(WAIT, due, NOW)

    assert saved_time() == expected


def test_a_schedule_that_exists_already_stays(schedules: WakeUpSchedules) -> None:
    schedules.wake_up(WAIT, NOW + timedelta(days=3), NOW)
    schedules.wake_up(WAIT, NOW + timedelta(days=4), NOW)

    assert saved_time() == "at(2026-12-25T10:31:00)"
