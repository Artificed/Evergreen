from dataclasses import dataclass, replace
from datetime import datetime

from evergreen.domain.customers import Customer, State, access_now
from evergreen.domain.emails import Email
from evergreen.domain.experiments import Part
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
class OwnEvent:
    type: str
    resource_id: str
    at: datetime
    email: Email | None = None

    @property
    def id(self) -> str:
        return f"{self.type.replace('.', '_')}_{self.resource_id}"


@dataclass(frozen=True, slots=True)
class Change[Event: StoredEvent | OwnEvent]:
    event: Event
    customer: Customer
    after: State
    saved_at: datetime
    latest_invoices: tuple[Invoice, ...] = ()
    tries: int = 1
    part: Part | None = None

    @property
    def version(self) -> int:
        return self.customer.version + 1

    @property
    def at(self) -> datetime:
        if isinstance(self.event, OwnEvent):
            return self.event.at
        return self.after.time(self.saved_at)

    @property
    def changed(self) -> list[str]:
        return changed_fields(state_record(self.customer.state), state_record(self.after))

    @property
    def fingerprints(self) -> dict[str, str]:
        if isinstance(self.event, OwnEvent):
            return self.customer.invoices
        return {each.id: fingerprint(invoice_record(each)) for each in self.latest_invoices}

    @property
    def invoices(self) -> list[Invoice]:
        known, latest = self.customer.invoices, self.fingerprints
        return [each for each in self.latest_invoices if known.get(each.id) != latest[each.id]]

    @property
    def replaces_failing_card(self) -> bool:
        event, failing = self.event, self.customer.failing_card
        if isinstance(event, OwnEvent) or event.new_card is None or failing is None:
            return False
        return event.new_card != failing.id and event.created >= failing.since


def own_change(event: OwnEvent, customer: Customer, now: datetime) -> Change[OwnEvent]:
    after = replace(customer.state, access=access_now(customer.state, now))
    return Change(event, customer, after, now)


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


def event_record(event: StoredEvent | OwnEvent) -> Record:
    if isinstance(event, OwnEvent):
        source, new_card = "evergreen", False
    else:
        source, new_card = "stripe", event.new_card is not None
    return {
        "source": source,
        "type": event.type,
        "resource_id": event.resource_id,
        "new_card": new_card,
    }


def change_record(change: Change[StoredEvent] | Change[OwnEvent]) -> Record:
    return {
        "id": change.event.id,
        "customer_id": change.customer.id,
        "version": change.version,
        "at": change.at.isoformat(),
        "tries": change.tries,
        "again": change.part is not None and change.part.again,
        "event": event_record(change.event),
        "changed": change.changed,
        "before": state_record(change.customer.state),
        "after": state_record(change.after),
        "invoices": [invoice_record(invoice) for invoice in change.invoices],
    }
