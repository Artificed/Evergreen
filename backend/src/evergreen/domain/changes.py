from dataclasses import dataclass
from datetime import datetime

from evergreen.domain.customers import Customer, State
from evergreen.domain.records import Record, state_record


class AlreadyDoneError(Exception):
    pass


class OldVersionError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class StoredEvent:
    id: str
    type: str
    group: str
    received_at: datetime
    resource_id: str | None = None
    charge_id: str | None = None
    done: bool = False


@dataclass(frozen=True, slots=True)
class Change:
    event: StoredEvent
    customer: Customer
    after: State
    saved_at: datetime

    @property
    def version(self) -> int:
        return self.customer.version + 1

    @property
    def changed(self) -> list[str]:
        return changed_fields(state_record(self.customer.state), state_record(self.after))


def flat(record: Record, prefix: str = "") -> Record:
    fields: Record = {}
    for name, value in record.items():
        if isinstance(value, dict):
            fields |= flat(value, f"{prefix}{name}.")
        else:
            fields[prefix + name] = value
    return fields


def changed_fields(before: Record, after: Record) -> list[str]:
    old, new = flat(before), flat(after)
    return sorted(name for name in old | new if old.get(name) != new.get(name))


def change_record(change: Change) -> Record:
    return {
        "id": change.event.id,
        "customer_id": change.customer.id,
        "version": change.version,
        "at": (change.after.clock or change.saved_at).isoformat(),
        "event": {"type": change.event.type, "resource_id": change.event.resource_id},
        "changed": change.changed,
        "before": state_record(change.customer.state),
        "after": state_record(change.after),
    }
