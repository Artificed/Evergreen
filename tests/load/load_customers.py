import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Self

from evergreen.domain.plans import PRO, TEAM, Plan

NAME = re.compile(r"cus_load(\d+)x(\d+)")


@dataclass(frozen=True, slots=True)
class LoadCustomer:
    run: int
    number: int

    @classmethod
    def of(cls, stripe_id: str) -> Self | None:
        found = NAME.fullmatch(stripe_id)
        return cls(*map(int, found.groups())) if found else None

    @property
    def code(self) -> str:
        return f"load{self.run}x{self.number}"

    @property
    def id(self) -> str:
        return f"load-{self.run}-{self.number}"

    @property
    def stripe_id(self) -> str:
        return f"cus_{self.code}"

    @property
    def signed_up_at(self) -> datetime:
        return datetime.fromtimestamp(self.run * 60, UTC)

    @property
    def plan(self) -> Plan:
        return PRO if self.number % 3 else TEAM

    @property
    def seats(self) -> int:
        return 1 if self.plan is PRO else 5 * (1 + self.number % 20)

    @property
    def cents(self) -> int:
        return self.plan.monthly_cents * self.seats // self.plan.seats_per_price


def all_customers(run: int, count: int) -> Iterator[LoadCustomer]:
    return (LoadCustomer(run, number) for number in range(count))
