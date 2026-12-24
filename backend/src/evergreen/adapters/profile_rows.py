from datetime import datetime, timedelta

from evergreen.adapters.change_rows import IS_NEW, NewRow, customer_row
from evergreen.adapters.customer_rows import PROFILE
from evergreen.adapters.lists import List, listed
from evergreen.adapters.table_rows import expiry, key, sortable
from evergreen.domain.customers import Customer
from evergreen.domain.records import Record

KEEP_EXPIRED_IDS = timedelta(days=3)


def profile_record(customer: Customer, created_at: datetime) -> Record:
    return {
        "stripe_id": customer.stripe_id,
        "clock_id": customer.clock_id,
        "created_at": created_at.isoformat(),
        **listed(List.CUSTOMERS, sortable(created_at), customer.id),
    }


def lookup_record(customer: Customer) -> Record:
    lookup: Record = {"customer_id": customer.id}
    if customer.expires_at:
        lookup["customer_expires_at"] = expiry(customer.expires_at)["expires_at"]
        lookup |= expiry(customer.expires_at + KEEP_EXPIRED_IDS)
    return lookup


def profile_rows(customer: Customer, created_at: datetime) -> dict[str, NewRow]:
    lookups = {
        f"lookup {stripe_id}": NewRow(
            key(f"STRIPE#{stripe_id}", "STRIPE"), lookup_record(customer), IS_NEW
        )
        for stripe_id in (customer.stripe_id, customer.clock_id)
        if stripe_id
    }
    profile = profile_record(customer, created_at)
    return {"profile": customer_row(customer, PROFILE, profile, IS_NEW), **lookups}
