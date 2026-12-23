from datetime import datetime

from evergreen.adapters.change_rows import IS_NEW, NewRow, RowUpdate, customer_row
from evergreen.adapters.table_rows import key
from evergreen.domain.changes import StoredEvent
from evergreen.domain.customers import Customer
from evergreen.domain.experiments import Experiment, Part
from evergreen.domain.records import Record, experiment_record

EXPERIMENT = "NOW#EXPERIMENT"


def experiment_row(customer: Customer, experiment: Experiment) -> NewRow:
    read, record = customer.experiment, experiment_record(experiment)
    if read is None:
        return customer_row(customer, EXPERIMENT, record, IS_NEW)
    return customer_row(customer, EXPERIMENT, record, "id = :read", {":read": read.id})


def update(part: Part, changes: str, only_if: str, values: Record) -> RowUpdate:
    return RowUpdate(
        key(f"CUSTOMER#{part.customer_id}", EXPERIMENT),
        changes,
        f"id = :id AND {only_if}",
        {":id": part.experiment_id, **values},
    )


def handled_part(part: Part, now: datetime, *, news: bool) -> RowUpdate:
    changes = "SET handled_at = :now ADD handled :part"
    return update(
        part,
        f"{changes}, changed :part" if news else changes,
        "NOT contains(handled, :number)",
        {":now": now.isoformat(), ":part": {part.number}, ":number": part.number},
    )


def crashed(part: Part, event: StoredEvent, now: datetime) -> RowUpdate:
    return update(
        part,
        "SET crashed_at = :now, crashed_event_id = :event, event_type = :type",
        "attribute_not_exists(crashed_at)",
        {":now": now.isoformat(), ":event": event.id, ":type": event.type},
    )
