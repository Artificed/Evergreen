from dataclasses import dataclass
from uuid import uuid4

from evergreen.adapters.change_table import ChangeTable
from evergreen.adapters.stripe_pages import StripePages
from evergreen.adapters.stripe_subscriptions import StripeSubscriptions
from evergreen.clock import Clock
from evergreen.domain.customers import Customer
from evergreen.domain.plan_changes import (
    PREVIEW_LASTS,
    CheckoutPage,
    Choice,
    Preview,
    Refusal,
    RefusedError,
    check_change,
    check_paid,
    still_running,
    trial_days,
)
from evergreen.domain.subscriptions import Subscription


@dataclass(frozen=True, slots=True)
class Subscriptions:
    pages: StripePages
    billing: StripeSubscriptions
    changes: ChangeTable
    clock: Clock

    def start(self, customer: Customer, choice: Choice) -> CheckoutPage:
        now = self.clock()
        with self.changes.one_at_a_time(customer.id, now):
            self.pages.close_checkouts(customer)
            subscriptions = self.billing.every(customer)
            if still_running(subscriptions):
                raise RefusedError(Refusal.ALREADY_SUBSCRIBED)
            days = trial_days(choice, subscriptions)
            return self.pages.open_checkout(customer, choice, days, now)

    def open_portal(self, customer: Customer) -> str:
        with self.changes.one_at_a_time(customer.id, self.clock()):
            return self.pages.open_portal(customer)

    def preview(self, customer: Customer, choice: Choice) -> Preview:
        now = self.clock()
        with self.changes.one_at_a_time(customer.id, now):
            live = check_change(self.billing.live(customer, now), choice)
            preview = Preview(
                id=str(uuid4()),
                choice=choice,
                price=self.billing.price(customer, live, choice),
                subscription_id=live.subscription.id,
                item_id=live.item_id,
                fingerprint=live.fingerprint,
                time=live.time,
                ends_trial=live.on_trial,
                expires_at=(now + PREVIEW_LASTS).replace(microsecond=0),
            )
            self.changes.save_preview(customer.id, preview)
            return preview

    def change(self, customer: Customer, preview_id: str) -> tuple[Choice, str | None]:
        now = self.clock()
        with self.changes.one_at_a_time(customer.id, now):
            preview = self.changes.preview(customer.id, preview_id, now)
            if preview is None:
                raise RefusedError(Refusal.PREVIEW_GONE)
            live = check_paid(self.billing.live(customer, now))
            if live.choice == preview.choice:
                return preview.choice, None
            check_change(live, preview.choice)
            if preview.is_outdated(live):
                raise RefusedError(Refusal.PREVIEW_OUTDATED)
            return preview.choice, self.billing.change(preview)

    def set_to_cancel(self, customer: Customer, *, cancel: bool) -> Subscription:
        now = self.clock()
        with self.changes.one_at_a_time(customer.id, now):
            live = check_paid(self.billing.live(customer, now))
            if bool(live.subscription.cancel_at) == cancel:
                return live.subscription
            return self.billing.cancel_at_the_end(live, cancel=cancel)
