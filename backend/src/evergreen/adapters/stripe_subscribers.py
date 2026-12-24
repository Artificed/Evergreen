from collections.abc import Callable, Container
from datetime import datetime

from stripe import StripeClient

from evergreen.adapters.stripe_customers import clock_name, clocks_of
from evergreen.adapters.stripe_errors import without_details
from evergreen.adapters.stripe_objects import moment
from evergreen.domain.customers import Customer
from evergreen.domain.demo import DEMO_LASTS


class Subscribers:
    def __init__(self, client: Callable[[], StripeClient], environment: str) -> None:
        self._client = client
        self._environment = environment

    @without_details()
    def unknown(self, known: Container[str], now: datetime) -> list[Customer]:
        client, found = self._client(), []
        for clock in clocks_of(client, self._environment):
            customer_id = str(clock.name).removeprefix(clock_name(self._environment))
            created_at = moment(clock.created)
            expires_at = created_at + DEMO_LASTS
            if customer_id in known or expires_at <= now:
                continue
            subscriptions = client.v1.subscriptions.list(
                {"test_clock": clock.id, "status": "all", "limit": 1}
            )
            for each in subscriptions.data:
                stripe_id = str(each.customer)
                found.append(Customer(customer_id, stripe_id, clock.id, created_at, expires_at))
        return found
