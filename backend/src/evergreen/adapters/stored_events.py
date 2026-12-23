import json
from datetime import UTC, datetime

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
    data = json.loads(row["body"])["data"]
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
