from collections.abc import Callable
from datetime import datetime

from stripe import StripeClient

from evergreen.adapters.stripe_errors import without_details
from evergreen.domain.refunds import Refund

QUESTION_ID = "question_id"


class StripeRefunds:
    def __init__(self, client: Callable[[], StripeClient], clock: Callable[[], datetime]) -> None:
        self._client = client
        self._clock = clock

    @without_details()
    def pay_back(self, refund: Refund) -> None:
        notes = self._client().v1.credit_notes
        made = notes.list({"invoice": refund.invoice_id, "limit": 100})
        marks = [note.metadata.to_dict() for note in made.auto_paging_iter() if note.metadata]
        if any(mark.get(QUESTION_ID) == refund.question_id for mark in marks):
            return
        notes.create(
            {
                "invoice": refund.invoice_id,
                "amount": refund.amount,
                "refund_amount": refund.amount,
                "metadata": {QUESTION_ID: refund.question_id},
            },
            {"idempotency_key": f"refund-{refund.invoice_id}-{self._clock():%Y-%m-%dT%H}"},
        )
