from collections.abc import Iterable
from dataclasses import dataclass, replace

from evergreen.adapters.plan_change_table import PlanChangeTable
from evergreen.adapters.question_table import QuestionTable
from evergreen.adapters.stripe_subscriptions import StripeSubscriptions
from evergreen.clock import Clock
from evergreen.domain.changes import OldVersionError, OwnEvent
from evergreen.domain.customers import Customer
from evergreen.domain.refunds import Refund, RefundState, decided, refundable
from evergreen.domain.refusals import Refusal, RefusedError
from evergreen.own_events import SaveOutcome, save_own_event


def waiting(refunds: Iterable[Refund], invoice_id: str) -> Refund:
    for refund in refunds:
        if refund.invoice_id == invoice_id:
            if refund.state is not RefundState.WAITING:
                raise RefusedError(Refusal.REFUND_DECIDED)
            return refund
    raise RefusedError(Refusal.REFUND_NOT_FOUND)


@dataclass(frozen=True, slots=True)
class Refunds:
    store: QuestionTable
    billing: StripeSubscriptions
    changes: PlanChangeTable
    clock: Clock

    def decide(
        self, customer: Customer, invoice_id: str, *, approved: bool, note: str | None = None
    ) -> Refund:
        now = self.clock()
        with self.changes.one_at_a_time(customer, now):
            refunds = self.store.refunds(customer.id)
            refund = waiting(refunds, invoice_id)
            if approved and refund.amount > self._refundable(customer, refund, decided(refunds)):
                raise RefusedError(Refusal.REFUND_TOO_MUCH)
            state = RefundState.APPROVED if approved else RefundState.REJECTED
            time = customer.state.time(now)
            answer = replace(refund, state=state, decided_at=time, note=note)
            self._save(customer, answer, OwnEvent(f"refund.{state}", invoice_id, time))
            return answer

    def _refundable(self, customer: Customer, refund: Refund, promised: list[Refund]) -> int:
        return refundable(refund.invoice_id, self.billing.invoices(customer), promised)

    def _save(self, customer: Customer, refund: Refund, event: OwnEvent) -> None:
        try:
            together = self.store.with_decision(customer, refund)
            saved = save_own_event(customer.id, lambda *_: event, together, self.clock)
        except OldVersionError as error:
            raise RefusedError(Refusal.REFUND_DECIDED) from error
        if saved.outcome is not SaveOutcome.SAVED:
            raise RefusedError(Refusal.REFUND_DECIDED)
