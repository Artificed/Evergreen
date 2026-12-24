from dataclasses import replace
from datetime import UTC, datetime

from evergreen.adapters.experiment_rows import EXPERIMENT
from evergreen.adapters.table_rows import is_expired
from evergreen.domain.customers import Customer, State, access_now
from evergreen.domain.plans import Feature
from evergreen.domain.records import (
    Record,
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
CUSTOMER_ROWS = (PROFILE, SUBSCRIPTION, ACCESS, CARD, MOVE, EXPERIMENT)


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
        invoices=saved.get("invoices", {}),
        state=replace(state, access=access),
    )
