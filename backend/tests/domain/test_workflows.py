from dataclasses import replace

from saved_customers import DAY, NOW, make_customer, make_subscription

from evergreen.domain.customers import Customer, State
from evergreen.domain.invoices import LateInvoice
from evergreen.domain.late_payments import Step
from evergreen.domain.workflows import Run, RunStatus, Workflow, workflows_of

OLD = Run("in_1", RunStatus.RUNNING, NOW - 30 * DAY)
NEW = Run("in_2", RunStatus.RUNNING, NOW)
RUNS = {run.invoice_id: run for run in (OLD, NEW)}


def customer(late: LateInvoice | None = None) -> Customer:
    return replace(make_customer(), state=State(make_subscription(late_invoice=late)))


LATE = customer(LateInvoice("in_2", NOW))


def test_the_workflow_of_the_late_payment_says_when_it_goes_on() -> None:
    assert workflows_of(LATE, {"in_2": Step.REMINDER}, RUNS.get) == [
        Workflow(NEW, Step.REMINDER, NOW + 3 * DAY)
    ]
    assert workflows_of(LATE, {"in_2": Step.READ_ONLY}, RUNS.get) == [
        Workflow(NEW, Step.READ_ONLY, NOW + 7 * DAY)
    ]


def test_a_workflow_between_two_waits_has_no_next_step() -> None:
    assert workflows_of(LATE, {}, RUNS.get) == [Workflow(NEW)]


def test_a_workflow_that_ended_has_no_next_step() -> None:
    failed = replace(NEW, status=RunStatus.FAILED, ended_at=NOW + DAY)

    assert workflows_of(LATE, {"in_2": Step.REMINDER}, {"in_2": failed}.get) == [Workflow(failed)]


def test_a_workflow_that_waits_for_another_invoice_is_shown_too() -> None:
    waits = {"in_1": Step.READ_ONLY, "in_2": Step.REMINDER}

    assert workflows_of(LATE, waits, RUNS.get) == [
        Workflow(NEW, Step.REMINDER, NOW + 3 * DAY),
        Workflow(OLD, Step.READ_ONLY),
    ]
    assert workflows_of(customer(), {"in_1": Step.READ_ONLY}, RUNS.get) == [
        Workflow(OLD, Step.READ_ONLY)
    ]


def test_most_customers_have_no_workflow() -> None:
    assert workflows_of(customer(), {}, RUNS.get) == []
    assert workflows_of(make_customer(), {}, RUNS.get) == []
    assert workflows_of(LATE, {}, lambda _: None) == []
