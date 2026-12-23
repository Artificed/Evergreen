from datetime import UTC, datetime, timedelta
from typing import Any

from api_tools import Answer, Api, claims_of
from fake_stripe import Asked, FakeStripe

from evergreen.api.errors import DOCS
from evergreen.domain.customers import Customer

GUEST = claims_of("demo-1")
CHANGE = "/v1/subscription/change"


class Shop:
    def __init__(self, api: Api, stripe: FakeStripe) -> None:
        self.api = api
        self.stripe = stripe
        now = datetime.now(UTC)
        stripe.clocks["clock_1"] = {
            "id": "clock_1",
            "object": "test_helpers.test_clock",
            "frozen_time": int(now.timestamp()),
            "status": "ready",
        }
        stripe.customers["cus_1"] = {"id": "cus_1", "test_clock": "clock_1"}
        customer = Customer("demo-1", "cus_1", "clock_1", expires_at=now + timedelta(hours=24))
        api.table.register(customer, now)

    def post(self, path: str, body: Any = None, key: str | None = None) -> Answer:  # noqa: ANN401
        headers = {"idempotency-key": key} if key else {}
        return self.api.call("POST", path, body=body, claims=GUEST, headers=headers)

    def preview(self, plan: str = "team", seats: int | None = None) -> str:
        answer = self.post("/v1/subscription/preview", {"plan": plan, "seats": seats})
        assert answer.status == 200, answer.body
        preview_id: str = answer.body["id"]
        return preview_id

    def change(self, preview_id: str, key: str | None = None) -> Answer:
        return self.post(CHANGE, {"preview_id": preview_id}, key)

    def asked(self, method: str, path: str) -> list[Asked]:
        return [each for each in self.stripe.asked if (each.method, each.path) == (method, path)]

    @property
    def updates(self) -> list[Asked]:
        return [
            each
            for each in self.stripe.asked
            if each.method == "post" and each.path.startswith("subscriptions/")
        ]


def refused(answer: Answer) -> tuple[int, str]:
    return answer.status, answer.body["type"].removeprefix(f"{DOCS}#")
