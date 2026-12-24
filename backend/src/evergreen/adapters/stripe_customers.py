from collections.abc import Callable, Iterator
from datetime import datetime

from stripe import StripeClient
from stripe.test_helpers import TestClock

from evergreen.adapters.stripe_client import unless_missing, without_details
from evergreen.domain.customers import Customer


def clock_name(environment: str, customer_id: str = "") -> str:
    return f"evergreen/{environment}/{customer_id}"


class StripeDemoCustomers:
    def __init__(self, client: Callable[[], StripeClient], environment: str) -> None:
        self._client = client
        self._environment = environment

    @without_details()
    def create(self, customer_id: str, now: datetime) -> tuple[str, str]:
        api = self._client().v1
        clock = api.test_helpers.test_clocks.create(
            {
                "frozen_time": int(now.timestamp()),
                "name": clock_name(self._environment, customer_id),
            }
        )
        customer = api.customers.create(
            {
                "test_clock": clock.id,
                "name": "Demo visitor",
                "email": f"{customer_id}@example.com",
                "metadata": {"customer_id": customer_id},
            }
        )
        return customer.id, clock.id

    @without_details()
    def mark(self, customer: Customer, experiment_id: str) -> None:
        self._client().v1.customers.update(
            customer.stripe_id, {"metadata": {"experiment_id": experiment_id}}
        )


def clocks_of(client: StripeClient, environment: str) -> Iterator[TestClock]:
    listed = client.v1.test_helpers.test_clocks.list({"limit": 100})
    for clock in listed.auto_paging_iter():
        if (clock.name or "").startswith(clock_name(environment)):
            yield clock


class OldClocks:
    def __init__(self, client: Callable[[], StripeClient], environment: str) -> None:
        self._client = client
        self._environment = environment

    @without_details()
    def before(self, moment: datetime) -> list[str]:
        clocks = clocks_of(self._client(), self._environment)
        return [clock.id for clock in clocks if clock.created < moment.timestamp()]

    @without_details()
    def delete(self, clock_id: str) -> None:
        unless_missing(lambda: self._client().v1.test_helpers.test_clocks.delete(clock_id))
