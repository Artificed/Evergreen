from collections.abc import Callable
from datetime import datetime

from stripe import StripeClient

from evergreen.adapters.stripe_billing import moment
from evergreen.adapters.stripe_client import without_details
from evergreen.domain.time_travel import DemoClock


class StripeClocks:
    def __init__(self, client: Callable[[], StripeClient]) -> None:
        self._client = client

    @without_details()
    def read(self, clock_id: str) -> DemoClock:
        clock = self._client().v1.test_helpers.test_clocks.retrieve(clock_id)
        return DemoClock(moment(clock.frozen_time), clock.status == "advancing")

    @without_details()
    def move(self, clock_id: str, to: datetime) -> None:
        clocks = self._client().v1.test_helpers.test_clocks
        clocks.advance(clock_id, {"frozen_time": int(to.timestamp())})
