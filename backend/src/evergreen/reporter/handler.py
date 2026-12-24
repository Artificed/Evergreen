import json
import os
from datetime import UTC, datetime
from typing import Any

import boto3
from aws_lambda_powertools.utilities.typing import LambdaContext

from evergreen.adapters.aws import FAIL_FAST
from evergreen.adapters.cloudwatch import CloudWatch
from evergreen.adapters.health_table import HealthTable
from evergreen.domain.health import AlarmState, Health, Objective, health_record
from evergreen.entry import entry
from evergreen.log import logger

ENVIRONMENT = os.environ["ENVIRONMENT"]
ALARMS = json.loads(os.environ["ALARMS"])
OBJECTIVES = json.loads(os.environ["OBJECTIVES"])

cloudwatch = CloudWatch(boto3.client("cloudwatch", config=FAIL_FAST))
table = HealthTable(boto3.client("dynamodb", config=FAIL_FAST), os.environ["TABLE_NAME"])


def now() -> datetime:
    return datetime.now(UTC)


def check(moment: datetime) -> Health:
    objectives = tuple(
        Objective(
            name,
            objective["promise"],
            objective["goal"],
            cloudwatch.days(f"Evergreen/{ENVIRONMENT}", objective["metric"], moment),
        )
        for name, objective in OBJECTIVES.items()
    )
    return Health(moment, objectives, cloudwatch.alarms(ALARMS, f"evergreen-{ENVIRONMENT}-"))


@entry()
def handler(_event: object, _context: LambdaContext) -> dict[str, Any]:
    health = check(now())
    table.save(health)
    on = [alarm.name for alarm in health.alarms if alarm.state is AlarmState.ALARM]
    logger.info("Saved the health", extra={"alarms": on})
    return health_record(health)
