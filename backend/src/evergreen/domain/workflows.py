from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from evergreen.domain.customers import Customer
from evergreen.domain.invoices import LateInvoice
from evergreen.domain.late_payments import COMES_AFTER, Step


class RunStatus(StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    ABORTED = "aborted"
    PENDING_REDRIVE = "pending_redrive"


@dataclass(frozen=True, slots=True)
class Run:
    invoice_id: str
    status: RunStatus
    started_at: datetime
    ended_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class Workflow:
    run: Run
    next_step: Step | None = None
    due_at: datetime | None = None


def workflow_of(run: Run, waits_for: Step | None, late: LateInvoice | None) -> Workflow:
    if run.status is not RunStatus.RUNNING or waits_for is None:
        return Workflow(run)
    is_late = late is not None and late.id == run.invoice_id
    due_at = late.finalized_at + COMES_AFTER[waits_for] if late and is_late else None
    return Workflow(run, waits_for, due_at)


def workflows_of(
    customer: Customer, waits: Mapping[str, Step], find: Callable[[str], Run | None]
) -> list[Workflow]:
    subscription = customer.state.subscription
    late = subscription.late_invoice if subscription else None
    invoice_ids = {*waits, late.id} if late else set(waits)
    runs = [run for run in map(find, invoice_ids) if run]
    return [
        workflow_of(run, waits.get(run.invoice_id), late)
        for run in sorted(runs, key=lambda run: run.started_at, reverse=True)
    ]
