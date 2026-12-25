from dataclasses import replace
from datetime import UTC, datetime, timedelta

from evergreen.adapters.lists import List, index_keys
from evergreen.adapters.table_rows import (
    IS_NEW,
    NewRow,
    RowUpdate,
    expiry,
    is_expired,
    key,
    sortable,
)
from evergreen.domain.changes import StoredEvent
from evergreen.domain.customers import Customer, State, access_now
from evergreen.domain.experiments import Experiment, Part
from evergreen.domain.plans import Feature
from evergreen.domain.records import (
    Record,
    experiment_record,
    read_access,
    read_experiment,
    read_failing_card,
    read_move,
    read_subscription,
    to_moment,
)

PROFILE = "NOW#PROFILE"
SUBSCRIPTION = "NOW#SUBSCRIPTION"
ACCESS = "NOW#ACCESS"
CARD = "NOW#CARD"
MOVE = "NOW#MOVE"
EXPERIMENT = "NOW#EXPERIMENT"
CUSTOMER_ROWS = (PROFILE, SUBSCRIPTION, ACCESS, CARD, MOVE, EXPERIMENT)
KEEP_EXPIRED_IDS = timedelta(days=3)


def customer_row(
    customer: Customer, sort: str, record: Record, only_if: str = "", values: Record | None = None
) -> NewRow:
    row_key = key(f"CUSTOMER#{customer.id}", sort)
    return NewRow(row_key, record | expiry(customer.expires_at), only_if, values or {})


def read_customer(customer_id: str, rows: dict[str, Record], now: datetime) -> Customer | None:
    profile = rows.get(PROFILE)
    if profile is None or is_expired(profile, now):
        return None
    customer = Customer(
        id=customer_id,
        stripe_id=profile["stripe_id"],
        clock_id=profile["clock_id"],
        created_at=datetime.fromisoformat(profile["created_at"]),
        expires_at=datetime.fromtimestamp(int(profile["expires_at"]), UTC)
        if "expires_at" in profile
        else None,
        failing_card=read_failing_card(rows.get(CARD)),
        move=read_move(rows.get(MOVE)),
        experiment=read_experiment(rows.get(EXPERIMENT)),
    )
    if SUBSCRIPTION not in rows:
        return customer
    saved = rows[SUBSCRIPTION]
    state = State(
        subscription=saved["subscription"] and read_subscription(saved["subscription"]),
        entitled=frozenset(map(Feature, saved["entitled"])),
        clock=to_moment(saved["clock"]),
    )
    access = read_access(rows[ACCESS]) if ACCESS in rows else access_now(state, now)
    return replace(
        customer,
        version=int(saved["version"]),
        credit=int(saved.get("credit", 0)),
        invoice_fingerprints=saved.get("invoices", {}),
        state=replace(state, access=access),
    )


def profile_record(customer: Customer, created_at: datetime) -> Record:
    return {
        "stripe_id": customer.stripe_id,
        "clock_id": customer.clock_id,
        "created_at": created_at.isoformat(),
        **index_keys(List.CUSTOMERS, sortable(created_at), customer.id),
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


def experiment_row(customer: Customer, experiment: Experiment) -> NewRow:
    read, record = customer.experiment, experiment_record(experiment)
    if read is None:
        return customer_row(customer, EXPERIMENT, record, IS_NEW)
    return customer_row(customer, EXPERIMENT, record, "id = :read", {":read": read.id})


def update_experiment(part: Part, changes: str, only_if: str, values: Record) -> RowUpdate:
    return RowUpdate(
        key(f"CUSTOMER#{part.customer_id}", EXPERIMENT),
        changes,
        f"id = :id AND {only_if}",
        {":id": part.experiment_id, **values},
    )


def mark_part_handled(part: Part, now: datetime, *, changed: bool) -> RowUpdate:
    changes = "SET handled_at = :now ADD handled :part"
    return update_experiment(
        part,
        f"{changes}, changed :part" if changed else changes,
        "NOT contains(handled, :number)",
        {":now": now.isoformat(), ":part": {part.number}, ":number": part.number},
    )


def mark_crashed(part: Part, event: StoredEvent, now: datetime) -> RowUpdate:
    return update_experiment(
        part,
        "SET crashed_at = :now, crashed_event_id = :event, event_type = :type",
        "attribute_not_exists(crashed_at)",
        {":now": now.isoformat(), ":event": event.id, ":type": event.type},
    )
