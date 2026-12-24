from dataclasses import dataclass
from uuid import uuid4

from evergreen.adapters.billing_table import BillingTable
from evergreen.adapters.cognito_users import CognitoUsers
from evergreen.adapters.demo_limits import DemoLimits
from evergreen.adapters.stripe_customers import StripeDemoCustomers
from evergreen.clock import Clock
from evergreen.domain.customers import Customer
from evergreen.domain.demo import DEMO_LASTS, DEMO_PREFIX


@dataclass(frozen=True, slots=True)
class DemoAccounts:
    limits: DemoLimits
    stripe: StripeDemoCustomers
    store: BillingTable
    users: CognitoUsers
    clock: Clock

    def create(self, visitor: str) -> Customer:
        now = self.clock()
        self.limits.take(visitor, now)
        try:
            customer_id = f"{DEMO_PREFIX}{uuid4()}"
            stripe_id, clock_id = self.stripe.create(customer_id, now)
            customer = Customer(customer_id, stripe_id, clock_id, expires_at=now + DEMO_LASTS)
            self.store.register(customer, now)
            self.users.create_guest(customer_id)
        except Exception:
            self.limits.give_back(visitor, now)
            raise
        return customer
