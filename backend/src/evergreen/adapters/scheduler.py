import json
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from evergreen.domain.late_payments import Wait

if TYPE_CHECKING:
    from mypy_boto3_scheduler import EventBridgeSchedulerClient

MINUTE = timedelta(minutes=1)


def next_full_minute(moment: datetime) -> datetime:
    start = moment.astimezone(UTC).replace(second=0, microsecond=0)
    return start if start == moment else start + MINUTE


class WakeUpSchedules:
    def __init__(
        self,
        client: EventBridgeSchedulerClient,
        *,
        group: str,
        watcher_arn: str,
        role_arn: str,
        failures_arn: str,
    ) -> None:
        self._client = client
        self._group = group
        self._watcher_arn = watcher_arn
        self._role_arn = role_arn
        self._failures_arn = failures_arn

    def wake_up(self, wait: Wait, due: datetime, now: datetime) -> None:
        name = f"{wait.invoice_id}-{wait.step}"
        moment = next_full_minute(max(due, now + MINUTE))
        with suppress(self._client.exceptions.ConflictException):
            self._client.create_schedule(
                Name=name,
                GroupName=self._group,
                ScheduleExpression=f"at({moment:%Y-%m-%dT%H:%M:%S})",
                ScheduleExpressionTimezone="UTC",
                FlexibleTimeWindow={"Mode": "OFF"},
                ActionAfterCompletion="DELETE",
                Target={
                    "Arn": self._watcher_arn,
                    "RoleArn": self._role_arn,
                    "Input": json.dumps({"detail": {"id": name, "customer_id": wait.customer_id}}),
                    "DeadLetterConfig": {"Arn": self._failures_arn},
                },
            )
