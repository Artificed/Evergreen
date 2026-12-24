from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import boto3
import pytest
from api_tools import Api, Call, new_key
from fake_stripe import fail_with
from lambda_tools import remove, take
from saved_customers import DAY, NOW, make_subscription, save, send_receipt
from shop import GUEST, Shop, refused
from simulated_stripe import make_invoice

from evergreen.adapters.sqs import NotSentError
from evergreen.api import experiments
from evergreen.api.experiments import MAX_EXPERIMENTS
from evergreen.domain.changes import Change, StoredEvent
from evergreen.domain.customers import Customer
from evergreen.domain.experiments import EXPERIMENT_LASTS, Experiment, ExperimentKind, Part
from evergreen.domain.invoices import InvoiceStatus

RESEND = "/v1/demo/resend"
SHUFFLE = "/v1/demo/shuffle"
CRASH = "/v1/demo/crash"
TIME = "/v1/demo/time"
ALL = [RESEND, SHUFFLE, CRASH]


def customer_of(shop: Shop) -> Customer:
    customer = shop.api.table.account("demo-1", datetime.now(UTC))
    assert customer
    return customer


def experiment_of(shop: Shop) -> Experiment:
    experiment = customer_of(shop).experiment
    assert experiment
    return experiment


def shown(shop: Shop) -> Any:  # noqa: ANN401
    return shop.api.call("GET", "/v1/me", claims=GUEST).body["experiment"]


def queued() -> list[dict[str, Any]]:
    queue = boto3.client("sqs").get_queue_url(QueueName="evergreen-test-events.fifo")["QueueUrl"]
    found = []
    while messages := take(queue):
        found.extend(messages)
        for message in messages:
            remove(queue, message)
    return found


def finish(shop: Shop) -> None:
    experiment = experiment_of(shop)
    for number in range(1, experiment.sent + 1):
        shop.api.table.count_part(Part("demo-1", experiment.id, number), datetime.now(UTC))


@pytest.fixture
def busy_shop(shop: Shop) -> Shop:
    paid = make_invoice(1, NOW, InvoiceStatus.PAID)
    for invoices in ([], [], [paid]):
        save(shop.api.table, make_subscription(), clock=NOW, invoices=invoices)
    send_receipt(shop.api.table, "demo-1", paid)
    return shop


def test_the_last_webhook_is_sent_ten_more_times(busy_shop: Shop) -> None:
    answer = busy_shop.post(RESEND)

    started = answer.body.pop("started_at")
    assert datetime.now(UTC) - datetime.fromisoformat(started) < timedelta(seconds=5)
    assert (answer.status, answer.body) == (
        200,
        {
            "kind": "resend",
            "event_type": "invoice.paid",
            "sent": 10,
            "handled": 0,
            "changed": 0,
            "crashed_at": None,
            "handled_at": None,
        },
    )
    experiment = experiment_of(busy_shop)
    messages = queued()
    assert [message["Body"] for message in messages] == [
        '{"event_id": "evt_cus_1_3", "type": "invoice.paid", "part": {"customer_id": "demo-1", '
        f'"experiment_id": "{experiment.id}", "number": {number}, "again": false}}}}'
        for number in range(1, 11)
    ]
    assert {message["Attributes"]["MessageGroupId"] for message in messages} == {"cus_1"}


def test_the_events_of_the_last_month_are_sent_again_in_another_order(busy_shop: Shop) -> None:
    answer = busy_shop.post(SHUFFLE)

    assert (answer.status, answer.body["kind"], answer.body["sent"]) == (200, "shuffle", 3)
    bodies = "".join(message["Body"] for message in queued())
    assert bodies.count('"again": true') == 3
    for number in (1, 2, 3):
        assert bodies.count(f'"event_id": "evt_cus_1_{number}"') == 1


def test_a_shuffle_leaves_out_what_is_too_old_or_too_much(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(experiments, "MAX_SHUFFLED_EVENTS", 4)
    table = shop.api.table
    for clock in (NOW, NOW + 33 * DAY):
        for _ in range(3):
            save(table, make_subscription(period_end=NOW + 60 * DAY), clock=clock)
    newest = {"evt_cus_1_4", "evt_cus_1_5", "evt_cus_1_6"}

    assert shop.post(SHUFFLE).body["sent"] == 3
    assert {body.split('"')[3] for body in (each["Body"] for each in queued())} == newest
    finish(shop)

    for _ in range(3):
        save(table, make_subscription(period_end=NOW + 60 * DAY), clock=NOW + 33 * DAY)
    assert shop.post(SHUFFLE).body["sent"] == 4


def test_an_event_that_was_applied_again_is_sent_once_by_the_next_shuffle(
    busy_shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(experiments, "PAGE_SIZE", 2)
    table = busy_shop.api.table
    busy_shop.post(SHUFFLE)
    name = experiment_of(busy_shop).id
    for number in (1, 2, 3):
        customer, at = customer_of(busy_shop), NOW + timedelta(minutes=number)
        event = StoredEvent("evt_cus_1_1", "invoice.paid", "cus_1", NOW, NOW, "in_1")
        part = Part("demo-1", name, number, again=True)
        table.save(Change(event, customer, customer.state, at, part=part))

    assert busy_shop.post(SHUFFLE).body["sent"] == 3


def test_a_crash_waits_for_an_event_that_stripe_really_sends(shop: Shop) -> None:
    answer = shop.post(CRASH)

    assert (answer.status, answer.body["kind"], answer.body["sent"]) == (200, "crash", 1)
    assert answer.body["event_type"] is None
    [asked] = shop.stripe.asked
    assert (asked.method, asked.path) == ("post", "customers/cus_1")
    assert asked.fields == {"metadata[experiment_id]": experiment_of(shop).id}
    assert queued() == []


def test_the_page_can_see_how_far_an_experiment_is(busy_shop: Shop) -> None:
    assert shown(busy_shop) is None

    started = busy_shop.post(RESEND).body
    assert shown(busy_shop) == started

    finish(busy_shop)
    page = shown(busy_shop)
    assert (page["handled"], page["changed"]) == (10, 0)
    assert page["handled_at"]


def test_an_experiment_is_over_after_ten_minutes(
    busy_shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    busy_shop.post(RESEND)
    services = busy_shop.api.module.app.state.services

    def later() -> datetime:
        return datetime.now(UTC) + EXPERIMENT_LASTS

    experiments = replace(services.experiments, clock=later)
    monkeypatch.setattr(
        busy_shop.api.module.app.state,
        "services",
        replace(services, clock=later, experiments=experiments),
    )

    assert shown(busy_shop) is None
    assert busy_shop.post(SHUFFLE).status == 200


def test_a_result_is_gone_once_the_clock_moves_on(busy_shop: Shop) -> None:
    busy_shop.post(RESEND)
    finish(busy_shop)
    assert shown(busy_shop)["handled"] == 10

    busy_shop.post(TIME, {"skip": "day"})

    assert shown(busy_shop) is None


def test_an_experiment_that_ends_while_the_clock_moves_is_still_shown(shop: Shop) -> None:
    shop.post(CRASH)
    shop.post(TIME, {"skip": "day"})
    assert shown(shop)["handled"] == 0

    finish(shop)

    assert shown(shop)["handled"] == 1


@pytest.mark.parametrize("path", ALL)
def test_only_one_experiment_runs_at_a_time(busy_shop: Shop, path: str) -> None:
    busy_shop.post(RESEND)
    before = experiment_of(busy_shop)

    assert refused(busy_shop.post(path)) == (409, "experiment-running")
    assert experiment_of(busy_shop) == before

    finish(busy_shop)
    assert busy_shop.post(path).status == 200
    assert experiment_of(busy_shop).count == 2


def test_two_experiments_that_start_in_the_same_moment_are_one(busy_shop: Shop) -> None:
    answers = busy_shop.api.together(*(Call("POST", RESEND, claims=GUEST) for _ in range(5)))

    assert sorted(answer.status for answer in answers) == [200, 409, 409, 409, 409]
    assert len(queued()) == 10


@pytest.mark.parametrize("path", ALL)
def test_an_account_can_only_start_so_many_experiments(busy_shop: Shop, path: str) -> None:
    last = Experiment("last", ExperimentKind.CRASH, NOW, sent=0, count=MAX_EXPERIMENTS)
    busy_shop.api.table.save_experiment(customer_of(busy_shop), last)

    assert refused(busy_shop.post(path)) == (429, "experiment-limit")
    assert queued() == []


@pytest.mark.parametrize("path", ALL)
def test_no_experiment_starts_while_the_clock_moves(busy_shop: Shop, path: str) -> None:
    busy_shop.post(TIME, {"skip": "day"})

    assert refused(busy_shop.post(path)) == (409, "clock-moving")


@pytest.mark.parametrize("path", ALL)
def test_a_customer_without_a_test_clock_has_no_experiments(api: Api, path: str) -> None:
    save(api.table, make_subscription(), customer=Customer("demo-1", "cus_1"))

    assert refused(api.call("POST", path, claims=GUEST)) == (403, "not-allowed")


@pytest.mark.parametrize("path", [RESEND, SHUFFLE])
def test_without_an_event_there_is_nothing_to_send_again(shop: Shop, path: str) -> None:
    assert refused(shop.post(path)) == (409, "no-events")
    assert customer_of(shop).experiment is None


@pytest.mark.parametrize("path", ALL)
def test_the_same_request_starts_one_experiment(busy_shop: Shop, path: str) -> None:
    key = new_key()

    first, second = (busy_shop.post(path, key=key) for _ in range(2))

    assert (first.status, first.body) == (second.status, second.body)
    assert experiment_of(busy_shop).count == 1


def test_a_crash_that_stripe_never_heard_of_can_start_again(shop: Shop) -> None:
    shop.stripe.before = fail_with(ConnectionError("no answer"))
    assert refused(shop.post(CRASH)) == (503, "billing-unavailable")
    assert shown(shop) is None

    shop.stripe.before = lambda _: None
    assert shop.post(CRASH).status == 200


def test_a_queue_that_does_not_answer_ends_the_experiment(
    busy_shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: object) -> None:
        raise NotSentError

    queue = busy_shop.api.module.app.state.services.experiments.queue
    with monkeypatch.context() as patch:
        patch.setattr(type(queue), "send_parts", refuse)
        assert refused(busy_shop.post(RESEND)) == (500, "server-error")
    assert shown(busy_shop) is None

    assert busy_shop.post(RESEND).status == 200
