from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from evergreen.adapters.billing_table import BillingTable
from evergreen.adapters.change_rows import change_rows, invoice_rows
from evergreen.adapters.customer_rows import ACCESS, PROFILE, SUBSCRIPTION, read_customer
from evergreen.adapters.lists import Lists
from evergreen.adapters.profile_rows import profile_record, profile_rows
from evergreen.adapters.table_rows import IS_NEW, NewRow, expiry, key, sortable
from evergreen.domain.changes import Change, Correction
from evergreen.domain.customers import Customer
from evergreen.domain.reconciliation import Report, Saved, report_record
from evergreen.domain.records import Record, fingerprint, invoice_record, read_invoice

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient

CUSTOMERS_AT_ONCE = 100
NEWEST_INVOICES = 100
KEEP_REPORTS = timedelta(days=30)
STATE_ROWS = {"subscription": SUBSCRIPTION, "access": ACCESS}


def last_known(entry: Record) -> dict[str, Record]:
    after = entry["after"]
    subscription = {
        "version": entry["version"],
        "subscription": after["subscription"],
        "entitled": after["access"]["features"],
        "clock": None,
    }
    return {SUBSCRIPTION: subscription, ACCESS: after["access"]}


class ComparisonTable(BillingTable):
    def __init__(self, client: DynamoDBClient, table: str) -> None:
        super().__init__(client, table)
        self._lists = Lists(client, table)

    def customer_ids(self, now: datetime) -> Iterator[str]:
        page = self._lists.customer_ids(now, CUSTOMERS_AT_ONCE)
        yield from page.items
        while page.next_position:
            page = self._lists.customer_ids(now, CUSTOMERS_AT_ONCE, page.next_position)
            yield from page.items

    def saved(self, customer_id: str, lost: Customer | None, now: datetime) -> Saved | None:
        rows = known = self._current(customer_id)
        for entry in self.newest(customer_id, "TIMELINE", 1).items:
            known = last_known(entry) | rows
        if lost:
            profile = profile_record(lost, lost.created_at or now) | expiry(lost.expires_at)
            known = {PROFILE: profile} | known
        customer = read_customer(customer_id, known, now)
        if customer is None:
            return None
        expected = profile_rows(customer, customer.created_at or now)
        missing = {name for name, row in expected.items() if not self._has(row)}
        if SUBSCRIPTION in known:
            missing |= {name for name, sort in STATE_ROWS.items() if sort not in rows}
        invoices = self.newest(customer_id, "INVOICE", NEWEST_INVOICES).items
        prints = {row["id"]: fingerprint(invoice_record(read_invoice(row))) for row in invoices}
        return Saved(replace(customer, invoices=prints), frozenset(missing))

    def _has(self, row: NewRow) -> bool:
        found = self._client.get_item(TableName=self._table, Key=row.key, ConsistentRead=True)
        return "Item" in found

    def correct(self, change: Change[Correction], missing: frozenset[str]) -> None:
        customer = change.customer
        subscription, *others = change_rows(change)
        if "subscription" in missing:
            subscription = replace(subscription, only_if=IS_NEW, values={})
        profile = profile_rows(customer, customer.created_at or change.saved_at)
        restored = [row for name, row in profile.items() if name in missing]
        self._write(subscription, *others, *invoice_rows(change), *restored)

    def note(self, report: Report) -> None:
        record = report_record(report) | expiry(report.finished_at + KEEP_REPORTS)
        self._write(NewRow(key("RECONCILIATION", sortable(report.started_at)), record))
