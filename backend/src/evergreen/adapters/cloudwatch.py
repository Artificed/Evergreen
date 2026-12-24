from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from evergreen.domain.health import DAYS, Alarm, AlarmState, Day

if TYPE_CHECKING:
    from mypy_boto3_cloudwatch import CloudWatchClient
    from mypy_boto3_cloudwatch.type_defs import MetricAlarmTypeDef

SECONDS_OF_A_DAY = 86_400
STATES = {
    "ALARM": AlarmState.ALARM,
    "INSUFFICIENT_DATA": AlarmState.NO_DATA,
    "OK": AlarmState.OK,
}


def read_alarm(found: MetricAlarmTypeDef, prefix: str) -> Alarm:
    text, _, runbook = found["AlarmDescription"].partition(" Runbook: ")
    return Alarm(
        name=found["AlarmName"].removeprefix(prefix),
        state=STATES[found["StateValue"]],
        since=found.get("StateTransitionedTimestamp", found["StateUpdatedTimestamp"]),
        text=text,
        runbook=runbook,
    )


class CloudWatch:
    def __init__(self, client: CloudWatchClient) -> None:
        self._client = client

    def days(self, namespace: str, metric: str, now: datetime) -> tuple[Day, ...]:
        today = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        found = self._client.get_metric_statistics(
            Namespace=namespace,
            MetricName=metric,
            StartTime=today - timedelta(days=DAYS - 1),
            EndTime=now,
            Period=SECONDS_OF_A_DAY,
            Statistics=["SampleCount", "Sum"],
        )
        points = sorted(found["Datapoints"], key=lambda point: point["Timestamp"])
        return tuple(
            Day(
                point["Timestamp"].astimezone(UTC).date(),
                good=round(point["Sum"]),
                total=round(point["SampleCount"]),
            )
            for point in points
        )

    def alarms(self, names: Sequence[str], prefix: str) -> tuple[Alarm, ...]:
        if not names:
            return ()
        found = self._client.describe_alarms(AlarmNames=names, AlarmTypes=["MetricAlarm"])
        return tuple(read_alarm(alarm, prefix) for alarm in found["MetricAlarms"])
