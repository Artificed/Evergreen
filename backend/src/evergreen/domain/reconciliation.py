from dataclasses import dataclass, replace
from datetime import datetime

from evergreen.domain.changes import changed_fields
from evergreen.domain.customers import Customer, Latest, next_state
from evergreen.domain.records import Record, facts_record, fingerprint, invoice_record


@dataclass(frozen=True, slots=True)
class Saved:
    customer: Customer
    missing: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class Difference:
    customer_id: str
    fields: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Report:
    started_at: datetime
    finished_at: datetime
    compared: int
    differences: tuple[Difference, ...] = ()
    failed: tuple[str, ...] = ()


def saved_state(customer: Customer) -> Record:
    state = customer.state
    if not customer.version and customer.clock_id and customer.created_at:
        state = replace(state, clock=customer.created_at.replace(microsecond=0))
    return facts_record(state)


def differences(saved: Saved, latest: Latest, now: datetime) -> tuple[str, ...]:
    customer, missing = saved.customer, saved.missing
    after = facts_record(next_state(latest, now))
    changed = [] if "subscription" in missing else changed_fields(saved_state(customer), after)
    invoices = [
        f"invoice {each.id}"
        for each in latest.invoices
        if customer.invoice_fingerprints.get(each.id) != fingerprint(invoice_record(each))
    ]
    return (*sorted(missing), *changed, *invoices)


def report_record(report: Report) -> Record:
    return {
        "started_at": report.started_at.isoformat(),
        "finished_at": report.finished_at.isoformat(),
        "compared": report.compared,
        "differences": [
            {"customer_id": each.customer_id, "fields": list(each.fields)}
            for each in report.differences
        ],
        "failed": list(report.failed),
    }


def read_report(record: Record) -> Report:
    return Report(
        datetime.fromisoformat(record["started_at"]),
        datetime.fromisoformat(record["finished_at"]),
        int(record["compared"]),
        tuple(
            Difference(each["customer_id"], tuple(each["fields"])) for each in record["differences"]
        ),
        tuple(record["failed"]),
    )
