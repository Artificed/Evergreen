from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum

from evergreen.domain.records import Record

DAYS = 30


class AlarmState(StrEnum):
    ALARM = "alarm"
    NO_DATA = "no_data"
    OK = "ok"


@dataclass(frozen=True, slots=True)
class Day:
    day: date
    good: int
    total: int


@dataclass(frozen=True, slots=True)
class Objective:
    name: str
    promise: str
    goal: float
    days: tuple[Day, ...] = ()

    @property
    def good(self) -> int:
        return sum(day.good for day in self.days)

    @property
    def total(self) -> int:
        return sum(day.total for day in self.days)

    @property
    def budget_used(self) -> float | None:
        if not self.total:
            return None
        return (self.total - self.good) / self.total / (1 - self.goal)


@dataclass(frozen=True, slots=True)
class Alarm:
    name: str
    state: AlarmState
    since: datetime
    text: str
    runbook: str


@dataclass(frozen=True, slots=True)
class Health:
    checked_at: datetime
    objectives: tuple[Objective, ...]
    alarms: tuple[Alarm, ...]


def health_record(health: Health) -> Record:
    return {
        "checked_at": health.checked_at.isoformat(),
        "objectives": [
            {
                "name": objective.name,
                "promise": objective.promise,
                "goal": str(objective.goal),
                "days": [
                    {"day": day.day.isoformat(), "good": day.good, "total": day.total}
                    for day in objective.days
                ],
            }
            for objective in health.objectives
        ],
        "alarms": [
            {
                "name": alarm.name,
                "state": alarm.state.value,
                "since": alarm.since.isoformat(),
                "text": alarm.text,
                "runbook": alarm.runbook,
            }
            for alarm in health.alarms
        ],
    }


def read_day(record: Record) -> Day:
    return Day(date.fromisoformat(record["day"]), int(record["good"]), int(record["total"]))


def read_objective(record: Record) -> Objective:
    days = tuple(map(read_day, record["days"]))
    return Objective(record["name"], record["promise"], float(record["goal"]), days)


def read_alarm(record: Record) -> Alarm:
    since = datetime.fromisoformat(record["since"])
    return Alarm(
        record["name"], AlarmState(record["state"]), since, record["text"], record["runbook"]
    )


def read_health(record: Record) -> Health:
    return Health(
        datetime.fromisoformat(record["checked_at"]),
        tuple(map(read_objective, record["objectives"])),
        tuple(map(read_alarm, record["alarms"])),
    )
