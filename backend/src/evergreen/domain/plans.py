from dataclasses import dataclass
from enum import StrEnum


class Feature(StrEnum):
    ANALYTICS = "analytics"
    API_ACCESS = "api_access"
    EXPORT = "export"


@dataclass(frozen=True, slots=True)
class Plan:
    id: str
    name: str
    projects: int | None
    features: frozenset[Feature] = frozenset()
    monthly_cents: int = 0
    seats_per_price: int = 1


FREE = Plan(id="free", name="Free", projects=3)
PRO = Plan(
    id="pro",
    name="Pro",
    projects=50,
    features=frozenset({Feature.ANALYTICS, Feature.EXPORT}),
    monthly_cents=1000,
)
TEAM = Plan(
    id="team",
    name="Team",
    projects=None,
    features=frozenset({Feature.ANALYTICS, Feature.API_ACCESS, Feature.EXPORT}),
    monthly_cents=3000,
    seats_per_price=5,
)

PLANS = {plan.id: plan for plan in (FREE, PRO, TEAM)}
PAID_PLANS = (PRO, TEAM)
MOST_SEATS = 500
