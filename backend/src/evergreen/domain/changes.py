from dataclasses import dataclass
from datetime import datetime

from evergreen.domain.customers import Customer, State
from evergreen.domain.invoices import Invoice
from evergreen.domain.records import Record, fingerprint, invoice_record, state_record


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
    created: datetime
    resource_id: str | None = None
    charge_id: str | None = None
    new_card: str | None = None
    done: bool = False


@dataclass(frozen=True, slots=True)
class Change:
    event: StoredEvent
    customer: Customer
    after: State
    saved_at: datetime
    latest_invoices: tuple[Invoice, ...] = ()

    @property
    def version(self) -> int:
        return self.customer.version + 1

    @property
    def changed(self) -> list[str]:
        return changed_fields(state_record(self.customer.state), state_record(self.after))

    @property
    def fingerprints(self) -> dict[str, str]:
        return {each.id: fingerprint(invoice_record(each)) for each in self.latest_invoices}

    @property
    def invoices(self) -> list[Invoice]:
        known, latest = self.customer.invoices, self.fingerprints
        return [each for each in self.latest_invoices if known.get(each.id) != latest[each.id]]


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


def event_record(event: StoredEvent) -> Record:
    return {
        "source": "stripe",
        "type": event.type,
        "resource_id": event.resource_id,
        "new_card": event.new_card is not None,
    }


def change_record(change: Change) -> Record:
    return {
        "id": change.event.id,
        "customer_id": change.customer.id,
        "version": change.version,
        "at": (change.after.clock or change.saved_at).isoformat(),
        "event": event_record(change.event),
        "changed": change.changed,
        "before": state_record(change.customer.state),
        "after": state_record(change.after),
        "invoices": [invoice_record(invoice) for invoice in change.invoices],
    }
