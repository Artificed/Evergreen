import json
from datetime import UTC, datetime

from evergreen.adapters.table_rows import unpack
from evergreen.domain.changes import StoredEvent
from evergreen.domain.records import Record

CARD = "default_payment_method"


def new_card(data: Record) -> str | None:
    resource, before = data["object"], data.get("previous_attributes") or {}
    if resource["object"] == "customer":
        resource = resource.get("invoice_settings", {})
        before = before.get("invoice_settings", {})
    return resource[CARD] if CARD in before else None


def read_stored_event(event_id: str, row: Record) -> StoredEvent:
    body = row["body"]
    data = json.loads(body if isinstance(body, str) else unpack(bytes(body)))["data"]
    resource = data["object"]
    return StoredEvent(
        id=event_id,
        type=row["type"],
        group=row["group"],
        received_at=datetime.fromisoformat(row["received_at"]),
        created=datetime.fromtimestamp(int(row["created"]), UTC),
        resource_id=resource.get("id"),
        charge_id=resource["charge"] if resource["object"] == "dispute" else None,
        new_card=new_card(data),
        done="done_at" in row,
    )
