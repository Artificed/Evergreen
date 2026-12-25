import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from typing import Any

from evergreen.domain.access import Access, Banner
from evergreen.domain.customers import ClockMove, FailingCard, State
from evergreen.domain.experiments import Experiment, ExperimentKind
from evergreen.domain.invoices import DueInvoice, Invoice, InvoiceStatus, LateInvoice, Line
from evergreen.domain.plan_changes import Choice, Preview, Price
from evergreen.domain.plans import PLANS, Feature
from evergreen.domain.questions import Question, QuestionState
from evergreen.domain.refunds import Refund, RefundState
from evergreen.domain.subscriptions import Status, Subscription

type Record = dict[str, Any]


@dataclass(frozen=True, slots=True)
class Page[Item]:
    items: list[Item]
    next_position: str | None = None


def to_text(moment: datetime | None) -> str | None:
    return moment.isoformat() if moment else None


def to_moment(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text) if text else None


def subscription_record(subscription: Subscription) -> Record:
    late, due = subscription.late_invoice, subscription.due_invoice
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
        "cancel_reason": subscription.cancel_reason,
        "ended_at": to_text(subscription.ended_at),
        "late_invoice": late and {"id": late.id, "finalized_at": late.finalized_at.isoformat()},
        "due_invoice": due
        and {
            "total": due.total,
            "amount_due": due.amount_due,
            "charged_at": due.charged_at.isoformat(),
        },
    }


def read_subscription(record: Record) -> Subscription:
    late, due = record["late_invoice"], record.get("due_invoice")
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
        cancel_reason=record.get("cancel_reason"),
        ended_at=to_moment(record.get("ended_at")),
        late_invoice=late and LateInvoice(late["id"], datetime.fromisoformat(late["finalized_at"])),
        due_invoice=due
        and DueInvoice(
            int(due["total"]), int(due["amount_due"]), datetime.fromisoformat(due["charged_at"])
        ),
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


def facts_record(state: State) -> Record:
    return {
        "subscription": state.subscription and subscription_record(state.subscription),
        "entitled": sorted(state.entitled),
        "clock": to_text(state.clock),
    }


def state_record(state: State) -> Record:
    return {
        "subscription": state.subscription and subscription_record(state.subscription),
        "access": access_record(state.access),
    }


def failing_card_record(card: FailingCard) -> Record:
    return {
        "id": card.id,
        "subscription_id": card.subscription_id,
        "since": card.since.isoformat(),
    }


def read_failing_card(record: Record | None) -> FailingCard | None:
    if record is None or record["id"] is None:
        return None
    since = datetime.fromisoformat(record["since"])
    return FailingCard(record["id"], record["subscription_id"], since)


def move_record(move: ClockMove) -> Record:
    return {"to": move.to.isoformat(), "given_up_at": move.given_up_at.isoformat()}


def read_move(record: Record | None) -> ClockMove | None:
    if record is None:
        return None
    return ClockMove(
        datetime.fromisoformat(record["to"]), datetime.fromisoformat(record["given_up_at"])
    )


def experiment_record(experiment: Experiment) -> Record:
    return {
        "id": experiment.id,
        "kind": experiment.kind.value,
        "started_at": experiment.started_at.isoformat(),
        "sent": experiment.sent,
        "count": experiment.count,
        "event_type": experiment.event_type,
    }


def read_experiment(record: Record | None) -> Experiment | None:
    if record is None:
        return None
    return Experiment(
        id=record["id"],
        kind=ExperimentKind(record["kind"]),
        started_at=datetime.fromisoformat(record["started_at"]),
        sent=int(record["sent"]),
        count=int(record["count"]),
        event_type=record["event_type"],
        handled=len(record.get("handled", ())),
        changed=len(record.get("changed", ())),
        handled_at=to_moment(record.get("handled_at")),
        crashed_at=to_moment(record.get("crashed_at")),
        crashed_event_id=record.get("crashed_event_id"),
    )


def line_records(lines: Iterable[Line]) -> list[Record]:
    return [{"description": line.description, "amount": line.amount} for line in lines]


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
        "paid_at": to_text(invoice.paid_at),
        "lines": line_records(invoice.lines),
        **({"refunded": invoice.refunded} if invoice.refunded else {}),
    }


def read_lines(records: Iterable[Record]) -> tuple[Line, ...]:
    return tuple(Line(line["description"], int(line["amount"])) for line in records)


def read_invoice(record: Record) -> Invoice:
    return Invoice(
        id=record["id"],
        number=record["number"],
        subscription_id=None,
        status=InvoiceStatus(record["status"]),
        unpaid=record["status"] == InvoiceStatus.OPEN,
        finalized_at=datetime.fromisoformat(record["finalized_at"]),
        reason=record["reason"],
        currency=record["currency"],
        total=int(record["total"]),
        amount_due=int(record["amount_due"]),
        amount_paid=int(record["amount_paid"]),
        refunded=int(record.get("refunded", 0)),
        paid_at=to_moment(record.get("paid_at")),
        lines=read_lines(record["lines"]),
        page_url=record.get("page_url"),
        pdf_url=record.get("pdf_url"),
    )


def refund_record(refund: Refund) -> Record:
    return {
        "invoice_id": refund.invoice_id,
        "number": refund.number,
        "amount": refund.amount,
        "currency": refund.currency,
        "asked_at": refund.asked_at.isoformat(),
        "question_id": refund.question_id,
        "refund_state": refund.state.value,
        "decided_at": to_text(refund.decided_at),
        "note": refund.note,
    }


def read_refund(record: Record) -> Refund:
    return Refund(
        invoice_id=record["invoice_id"],
        number=record["number"],
        amount=int(record["amount"]),
        currency=record["currency"],
        asked_at=datetime.fromisoformat(record["asked_at"]),
        question_id=record["question_id"],
        state=RefundState(record["refund_state"]),
        decided_at=to_moment(record["decided_at"]),
        note=record["note"],
    )


def question_record(question: Question) -> Record:
    return {
        "id": question.id,
        "question": question.text,
        "asked_at": question.asked_at.isoformat(),
        "question_state": question.state.value,
        "answer": question.answer,
    }


def read_question(record: Record) -> Question:
    return Question(
        id=record["id"],
        text=record["question"],
        asked_at=datetime.fromisoformat(record["asked_at"]),
        state=QuestionState(record["question_state"]),
        answer=record["answer"],
    )


def preview_record(preview: Preview) -> Record:
    price = preview.price
    return {
        "id": preview.id,
        "plan": preview.choice.plan.id,
        "seats": preview.choice.seats,
        "price_id": price.price_id,
        "currency": price.currency,
        "due_today": price.due_today,
        "credit": price.credit,
        "lines": line_records(price.lines),
        "already_refunded": price.already_refunded,
        "subscription_id": preview.subscription_id,
        "item_id": preview.item_id,
        "fingerprint": preview.fingerprint,
        "time": preview.time.isoformat(),
        "ends_trial": preview.ends_trial,
        "expires_at": int(preview.expires_at.timestamp()),
    }


def read_preview(record: Record) -> Preview:
    return Preview(
        id=record["id"],
        choice=Choice(PLANS[record["plan"]], int(record["seats"])),
        price=Price(
            price_id=record["price_id"],
            currency=record["currency"],
            due_today=int(record["due_today"]),
            credit=int(record["credit"]),
            lines=read_lines(record["lines"]),
            already_refunded=int(record.get("already_refunded", 0)),
        ),
        subscription_id=record["subscription_id"],
        item_id=record["item_id"],
        fingerprint=record["fingerprint"],
        time=datetime.fromisoformat(record["time"]),
        ends_trial=record["ends_trial"],
        expires_at=datetime.fromtimestamp(int(record["expires_at"]), UTC),
    )


def fingerprint(record: Record) -> str:
    return sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()[:16]
