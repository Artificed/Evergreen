import json
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from typing import Any

from evergreen.domain.access import Access, Banner
from evergreen.domain.customers import State
from evergreen.domain.invoices import Invoice, LateInvoice
from evergreen.domain.plans import PLANS, Feature
from evergreen.domain.subscriptions import Status, Subscription

type Record = dict[str, Any]


@dataclass(frozen=True, slots=True)
class Page:
    items: list[Record]
    next_position: str | None = None


def to_text(moment: datetime | None) -> str | None:
    return moment.isoformat() if moment else None


def to_moment(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text) if text else None


def subscription_record(subscription: Subscription) -> Record:
    late = subscription.late_invoice
    return {
        "id": subscription.id,
        "status": subscription.status.value,
        "plan": subscription.plan.id,
        "seats": subscription.seats,
        "created": subscription.created.isoformat(),
        "period_start": subscription.period_start.isoformat(),
        "period_end": subscription.period_end.isoformat(),
        "trial_end": to_text(subscription.trial_end),
        "cancel_at": to_text(subscription.cancel_at),
        "late_invoice": late and {"id": late.id, "finalized_at": late.finalized_at.isoformat()},
    }


def read_subscription(record: Record) -> Subscription:
    late = record["late_invoice"]
    return Subscription(
        id=record["id"],
        status=Status(record["status"]),
        plan=PLANS[record["plan"]],
        seats=int(record["seats"]),
        created=datetime.fromisoformat(record["created"]),
        period_start=datetime.fromisoformat(record["period_start"]),
        period_end=datetime.fromisoformat(record["period_end"]),
        trial_end=to_moment(record["trial_end"]),
        cancel_at=to_moment(record["cancel_at"]),
        late_invoice=late and LateInvoice(late["id"], datetime.fromisoformat(late["finalized_at"])),
    )


def access_record(access: Access) -> Record:
    return {
        "plan": access.plan.id,
        "projects": access.plan.projects,
        "features": sorted(access.features),
        "read_only": access.read_only,
        "banner": access.banner and access.banner.value,
        "valid_until": to_text(access.valid_until),
    }


def read_access(record: Record) -> Access:
    return Access(
        plan=PLANS[record["plan"]],
        features=frozenset(map(Feature, record["features"])),
        read_only=record["read_only"],
        banner=record["banner"] and Banner(record["banner"]),
        valid_until=to_moment(record["valid_until"]),
    )


def state_record(state: State) -> Record:
    return {
        "subscription": state.subscription and subscription_record(state.subscription),
        "access": access_record(state.access),
    }


def invoice_record(invoice: Invoice) -> Record:
    return {
        "id": invoice.id,
        "number": invoice.number,
        "status": invoice.status.value,
        "finalized_at": invoice.finalized_at.isoformat(),
        "reason": invoice.reason,
        "currency": invoice.currency,
        "total": invoice.total,
        "amount_due": invoice.amount_due,
        "amount_paid": invoice.amount_paid,
        "lines": [
            {"description": line.description, "amount": line.amount} for line in invoice.lines
        ],
    }


def fingerprint(record: Record) -> str:
    return sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()[:16]
