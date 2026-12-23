from collections.abc import Callable
from datetime import datetime

from stripe import StripeClient

from evergreen.adapters.stripe_errors import unless_missing, without_details


class StripeDemoCustomers:
    def __init__(self, client: Callable[[], StripeClient], environment: str) -> None:
        self._client = client
        self._prefix = f"evergreen/{environment}/"

    @without_details()
    def create(self, customer_id: str, now: datetime) -> tuple[str, str]:
        api = self._client().v1
        clock = api.test_helpers.test_clocks.create(
            {"frozen_time": int(now.timestamp()), "name": f"{self._prefix}{customer_id}"}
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
    def clocks_before(self, moment: datetime) -> list[str]:
        listed = self._client().v1.test_helpers.test_clocks.list({"limit": 100})
        return [
            clock.id
            for clock in listed.auto_paging_iter()
            if (clock.name or "").startswith(self._prefix) and clock.created < moment.timestamp()
        ]

    @without_details()
    def delete_clock(self, clock_id: str) -> None:
        unless_missing(lambda: self._client().v1.test_helpers.test_clocks.delete(clock_id))
