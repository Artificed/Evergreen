from collections.abc import Callable
from datetime import date, datetime
from typing import Self

from pydantic import Field

from evergreen.api.models import Answer
from evergreen.domain.health import AlarmState, Health
from evergreen.domain.reconciliation import Report


class DayOfAnObjective(Answer):
    day: date
    good: int
    total: int


class ObjectiveState(Answer):
    name: str
    promise: str
    goal: float = Field(description="Share of all events that have to be good, like 0.999")
    good: int
    total: int
    budget_used: float | None = Field(
        description="Share of the allowed errors that happened. It's more than 1 when the goal "
        "was missed, and null when nothing was measured"
    )
    days: list[DayOfAnObjective] = Field(description="The last 30 days without the empty ones")


class AlarmStatus(Answer):
    name: str
    state: AlarmState
    since: datetime
    text: str = Field(description="What it means when this alarm is on")
    runbook: str = Field(description="Address of the page that explains what to do")


class DifferentAccount(Answer):
    customer_id: str
    fields: list[str] = Field(
        description="What was different. It's empty when the account couldn't be compared"
    )


class LastComparison(Answer):
    started_at: datetime
    finished_at: datetime
    compared: int
    corrected: int = Field(description="Accounts that were different from Stripe")
    failed: int = Field(description="Accounts that couldn't be compared")
    accounts: list[DifferentAccount] = Field(description="A visitor only finds their own here")

    @classmethod
    def of(cls, report: Report, may_see: Callable[[str], bool]) -> Self:
        found = [(each.customer_id, list(each.fields)) for each in report.differences]
        found += [(customer_id, []) for customer_id in report.failed]
        return cls(
            started_at=report.started_at,
            finished_at=report.finished_at,
            compared=report.compared,
            corrected=len(report.differences),
            failed=len(report.failed),
            accounts=[
                DifferentAccount(customer_id=customer_id, fields=fields)
                for customer_id, fields in found
                if may_see(customer_id)
            ],
        )


class SiteHealth(Answer):
    checked_at: datetime | None = Field(description="Null when nothing was measured yet")
    objectives: list[ObjectiveState]
    alarms: list[AlarmStatus]
    comparison: LastComparison | None = Field(description="The last comparison with Stripe")

    @classmethod
    def of(
        cls, health: Health | None, report: Report | None, may_see: Callable[[str], bool]
    ) -> Self:
        return cls(
            checked_at=health and health.checked_at,
            objectives=[
                ObjectiveState.model_validate(each, from_attributes=True)
                for each in (health.objectives if health else ())
            ],
            alarms=[
                AlarmStatus.model_validate(each, from_attributes=True)
                for each in (health.alarms if health else ())
            ],
            comparison=report and LastComparison.of(report, may_see),
        )
