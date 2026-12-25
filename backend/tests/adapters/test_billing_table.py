import json
from collections import Counter
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError
from memory_store import MemoryStore
from moto import mock_aws
from simulated_stripe import make_invoice
from tables import TABLE, Table, create_table, read_rows

from evergreen.adapters.billing_table import MissingEventError
from evergreen.adapters.change_rows import OUTBOX_PARTS, outbox_part
from evergreen.adapters.demo_table import DemoTable
from evergreen.domain.access import Banner, decide
from evergreen.domain.changes import (
    AlreadyDoneError,
    Change,
    OldVersionError,
    OwnEvent,
    StoredEvent,
    change_record,
    own_change,
)
from evergreen.domain.customers import ClockMove, Customer, ExpiredCustomerError, FailingCard, State
from evergreen.domain.emails import Email, EmailKind
from evergreen.domain.invoices import Invoice, InvoiceStatus, LateInvoice
from evergreen.domain.plans import PRO, TEAM
from evergreen.domain.subscriptions import Status, Subscription

NOW = datetime(2026, 12, 22, 10, 30, 0, 123456, tzinfo=UTC)
DAY = timedelta(days=1)
CUSTOMER = Customer("customer-1", stripe_id="cus_1", clock_id="clock_1", created_at=NOW)
EVENT = StoredEvent(
    "evt_1",
    "customer.subscription.updated",
    "cus_1",
    received_at=NOW,
    created=NOW.replace(microsecond=0),
    resource_id="sub_1",
)
LATE = Subscription(
    id="sub_1",
    status=Status.PAST_DUE,
    plan=TEAM,
    seats=7,
    created=NOW - timedelta(days=60),
    period_start=NOW - timedelta(days=2),
    period_end=NOW + timedelta(days=28),
    trial_end=NOW - timedelta(days=53),
    cancel_at=NOW + timedelta(days=28),
    late_invoice=LateInvoice("in_2", NOW - timedelta(days=2)),
)


type AnyStore = Table | MemoryStore


@pytest.fixture
def aws() -> Iterator[None]:
    with mock_aws():
        create_table()
        yield


@pytest.fixture
def table(aws: None) -> Table:  # noqa: ARG001
    store = Table()
    store.register(CUSTOMER, NOW)
    store.receive([EVENT])
    return store


@pytest.fixture(params=["table", "memory"])
def store(request: pytest.FixtureRequest) -> AnyStore:
    if request.param == "table":
        return request.getfixturevalue("table")  # type: ignore[no-any-return]
    memory = MemoryStore()
    memory.register(CUSTOMER, NOW)
    memory.receive([EVENT])
    return memory


def state(subscription: Subscription | None = LATE, clock: datetime | None = NOW) -> State:
    entitled = subscription.plan.features if subscription else frozenset()
    return State(subscription, entitled, clock, decide(subscription, entitled, NOW))


def change(
    customer: Customer = CUSTOMER,
    event: StoredEvent = EVENT,
    **more: Any,  # noqa: ANN401
) -> Change[StoredEvent]:
    return Change(event, customer, **{"after": state(), "saved_at": NOW, **more})


def rows(prefix: str) -> list[dict[str, Any]]:
    return [row for row in read_rows() if f"{row['pk']}/{row['sk']}".startswith(prefix)]


def test_a_customer_is_found_by_the_stripe_id_and_by_the_test_clock(store: AnyStore) -> None:
    assert store.by_stripe_id("cus_1", NOW) == CUSTOMER
    assert store.by_stripe_id("clock_1", NOW) == CUSTOMER
    assert store.by_stripe_id("cus_2", NOW) is None


@pytest.mark.parametrize(
    "after",
    [
        state(),
        state(clock=None),
        state(replace(LATE, status=Status.ACTIVE, plan=PRO, late_invoice=None, cancel_at=None)),
        state(replace(LATE, status=Status.CANCELED, late_invoice=None, trial_end=None)),
        state(None),
    ],
    ids=["late", "real clock", "active", "canceled", "no subscription"],
)
def test_what_was_saved_is_read_back_with_the_next_version(store: AnyStore, after: State) -> None:
    store.save(change(after=after))

    assert store.by_stripe_id("cus_1", NOW) == replace(CUSTOMER, version=1, state=after)


def test_a_subscription_with_missing_fields_can_be_read(table: Table) -> None:
    table.save(change())
    boto3.client("dynamodb").update_item(
        TableName=TABLE,
        Key={"pk": {"S": "CUSTOMER#customer-1"}, "sk": {"S": "NOW#SUBSCRIPTION"}},
        UpdateExpression="REMOVE subscription.cancel_reason, subscription.ended_at",
    )

    assert table.by_stripe_id("cus_1", NOW) == replace(CUSTOMER, version=1, state=state())


def test_the_access_is_worked_out_again_when_its_row_is_missing(table: Table) -> None:
    table.save(change())
    boto3.client("dynamodb").delete_item(
        TableName=TABLE, Key={"pk": {"S": "CUSTOMER#customer-1"}, "sk": {"S": "NOW#ACCESS"}}
    )

    assert table.by_stripe_id("cus_1", NOW) == replace(CUSTOMER, version=1, state=state())


def test_an_event_is_done_in_the_same_write_as_its_change(store: AnyStore) -> None:
    assert store.event("evt_1") == EVENT

    store.save(change())

    assert store.event("evt_1") == replace(EVENT, done=True)


def test_an_event_that_is_done_changes_nothing_again(store: AnyStore) -> None:
    store.save(change())
    saved = store.by_stripe_id("cus_1", NOW)
    assert saved

    with pytest.raises(AlreadyDoneError):
        store.save(change(saved, after=state(None)))

    assert store.by_stripe_id("cus_1", NOW) == saved


def test_an_old_version_changes_nothing_and_leaves_the_event_open(store: AnyStore) -> None:
    second = replace(EVENT, id="evt_2")
    store.receive([second])
    store.save(change())
    saved = store.by_stripe_id("cus_1", NOW)

    with pytest.raises(OldVersionError):
        store.save(change(event=second, after=state(None)))

    assert store.by_stripe_id("cus_1", NOW) == saved
    assert store.event("evt_2") == second


def test_a_later_version_replaces_the_one_that_was_read(store: AnyStore) -> None:
    second = replace(EVENT, id="evt_2")
    store.receive([second])
    store.save(change())
    first = store.by_stripe_id("cus_1", NOW)
    assert first

    store.save(change(first, second, after=state(None)))

    assert store.by_stripe_id("cus_1", NOW) == replace(CUSTOMER, version=2, state=state(None))


def test_a_skipped_event_is_done_too(store: AnyStore) -> None:
    store.skip(EVENT, "unknown_customer", NOW)

    assert store.event("evt_1").done
    with pytest.raises(AlreadyDoneError):
        store.skip(EVENT, "unknown_customer", NOW)
    with pytest.raises(AlreadyDoneError):
        store.save(change())


def test_a_change_writes_the_message_the_timeline_and_the_event(table: Table) -> None:
    table.save(change())

    record = json.loads(json.dumps(change_record(change())))
    [message] = rows("OUTBOX#")
    assert (message["pk"], message["sk"]) == (
        "OUTBOX#2026-12-22#9",
        "2026-12-22T10:30:00.123456+00:00#evt_1",
    )
    assert message["message"] == record
    assert message["expires_at"] == int((NOW + timedelta(days=30)).timestamp())

    [entry] = rows("CUSTOMER#customer-1/TIMELINE#")
    assert entry["sk"] == "TIMELINE#2026-12-22T10:30:00.123456+00:00#evt_1"
    assert {name: entry[name] for name in record} == record
    assert "expires_at" not in entry

    [event] = rows("EVENT#")
    assert (event["outcome"], event["done_at"]) == ("applied", NOW.isoformat())


def test_the_messages_of_a_day_are_spread_over_all_parts() -> None:
    found = Counter(outbox_part(f"customer-{number}") for number in range(1000))

    assert sorted(found) == list(range(OUTBOX_PARTS))
    assert max(found.values()) < 150


def invoice_rows() -> dict[str, str]:
    return {row["sk"]: row["status"] for row in rows("CUSTOMER#customer-1/INVOICE#")}


def test_only_the_invoices_that_changed_are_written_again(table: Table) -> None:
    def save(number: int, *invoices: Invoice) -> list[str]:
        event = replace(EVENT, id=f"evt_{number}")
        table.receive([event])
        customer = table.by_stripe_id("cus_1", NOW)
        assert customer
        table.save(change(customer, event, latest_invoices=invoices))
        [entry] = rows(f"CUSTOMER#customer-1/TIMELINE#{NOW.isoformat()}#evt_{number}")
        return [each["id"] for each in entry["invoices"]]

    first = make_invoice(1, NOW - timedelta(days=30), InvoiceStatus.PAID)
    second = make_invoice(2, NOW)
    with_new_link = replace(first, page_url="https://invoice.stripe.com/i/later")
    paid = replace(second, status=InvoiceStatus.PAID, unpaid=False)

    assert save(1, second, first) == ["in_2", "in_1"]
    assert save(2, second, with_new_link) == []
    assert save(3, paid, first) == ["in_2"]
    assert invoice_rows() == {
        "INVOICE#2026-11-22T10:30:00.123456+00:00#in_1": "paid",
        "INVOICE#2026-12-22T10:30:00.123456+00:00#in_2": "paid",
    }


def test_the_newest_invoices_come_first_and_in_pages(table: Table) -> None:
    invoices = tuple(make_invoice(n, NOW + timedelta(days=n)) for n in (5, 4, 3, 2, 1))
    table.save(change(latest_invoices=invoices))

    first = table.newest("customer-1", "INVOICE", limit=2)
    second = table.newest("customer-1", "INVOICE", limit=2, after=first.next_position)
    third = table.newest("customer-1", "INVOICE", limit=2, after=second.next_position)

    assert [[row["id"] for row in page.items] for page in (first, second, third)] == [
        ["in_5", "in_4"],
        ["in_3", "in_2"],
        ["in_1"],
    ]
    assert first.next_position == "2026-12-26T10:30:00.123456+00:00#in_4"
    assert third.next_position is None
    assert table.newest("customer-1", "INVOICE", limit=5).next_position is None
    assert table.newest("customer-2", "INVOICE", limit=5).items == []


def test_the_links_of_an_invoice_stay_out_of_the_timeline_and_the_message(table: Table) -> None:
    table.save(change(latest_invoices=(make_invoice(1, NOW),)))

    [invoice] = rows("CUSTOMER#customer-1/INVOICE#")
    assert invoice["page_url"] == "https://invoice.stripe.com/i/in_1"
    assert invoice["pdf_url"] == "https://pay.stripe.com/invoice/in_1/pdf"
    for row in rows("CUSTOMER#customer-1/TIMELINE#") + rows("OUTBOX#"):
        assert "stripe.com" not in json.dumps(row, default=str)


def test_every_row_of_a_demo_customer_expires_with_the_customer(table: Table) -> None:
    expires = NOW.replace(microsecond=0) + timedelta(hours=24)
    demo = Customer("customer-2", stripe_id="cus_2", clock_id="clock_2", expires_at=expires)
    table.register(demo, NOW)

    table.save(change(demo, latest_invoices=(make_invoice(1, NOW),)))

    written = rows("CUSTOMER#customer-2") + rows("OUTBOX#")
    assert len(written) == 6
    assert {int(row["expires_at"]) for row in written} == {int(expires.timestamp())}
    saved = table.by_stripe_id("cus_2", NOW)
    assert saved
    assert saved == replace(
        demo,
        created_at=NOW,
        version=1,
        state=state(),
        invoice_fingerprints=saved.invoice_fingerprints,
    )
    assert table.customer("customer-2", expires - timedelta(seconds=1)) == saved
    assert table.customer("customer-2", expires) is None


def test_the_stripe_ids_stay_a_few_days_longer_than_the_demo_customer(table: Table) -> None:
    expires = NOW.replace(microsecond=0) + timedelta(hours=24)
    table.register(Customer("customer-2", "cus_2", "clock_2", expires_at=expires), NOW)

    ids = rows("STRIPE#cus_2") + rows("STRIPE#clock_2")
    assert len(ids) == 2
    assert {int(row["expires_at"]) for row in ids} == {
        int((expires + timedelta(days=3)).timestamp())
    }
    for stripe_id in ("cus_2", "clock_2"):
        assert table.by_stripe_id(stripe_id, expires - timedelta(seconds=1)) is not None
        with pytest.raises(ExpiredCustomerError):
            table.by_stripe_id(stripe_id, expires)


def test_a_customer_is_found_by_our_own_id(table: Table) -> None:
    assert table.customer("customer-1", NOW) == CUSTOMER
    assert table.customer("customer-2", NOW) is None


def test_a_customer_is_registered_only_once(table: Table) -> None:
    with pytest.raises(ClientError, match="TransactionCanceled"):
        table.register(replace(CUSTOMER, id="customer-9"), NOW)

    assert table.by_stripe_id("cus_1", NOW) == CUSTOMER
    assert rows("CUSTOMER#customer-9") == []


def test_repeats_are_counted_on_the_event(table: Table) -> None:
    table.count_repeat(EVENT)
    table.count_repeat(EVENT)

    assert [row["repeats"] for row in rows("EVENT#")] == [2]


def test_an_event_that_was_never_stored_is_an_error(table: Table) -> None:
    with pytest.raises(MissingEventError):
        table.event("evt_9")
    with pytest.raises(ClientError, match="ConditionalCheckFailed"):
        table.count_repeat(replace(EVENT, id="evt_9"))
    assert rows("EVENT#evt_9") == []


def test_a_dispute_leads_to_its_charge(table: Table) -> None:
    dispute = replace(
        EVENT, id="evt_2", type="charge.dispute.created", resource_id="dp_1", charge_id="ch_1"
    )
    table.receive([dispute])

    assert table.event("evt_2") == dispute


@pytest.mark.parametrize(
    ("codes", "expected"),
    [
        (["None", "TransactionConflict", "None", "None", "None"], OldVersionError),
        (["TransactionConflict", "None", "None", "None", "None"], OldVersionError),
        (["ConditionalCheckFailed", "ConditionalCheckFailed", "None"], AlreadyDoneError),
        (["None", "ThrottlingError", "None", "None", "None"], ClientError),
    ],
    ids=["other write", "other write of the event", "done and old", "throttled"],
)
def test_a_refused_transaction_says_why(
    table: Table, monkeypatch: pytest.MonkeyPatch, codes: list[str], expected: type[Exception]
) -> None:
    client = boto3.client("dynamodb")

    def refuse(**_: object) -> None:
        raise client.exceptions.TransactionCanceledException(
            {
                "Error": {
                    "Code": "TransactionCanceledException",
                    "Message": "Transaction canceled",
                },
                "CancellationReasons": [{"Code": code} for code in codes],
            },
            "TransactWriteItems",
        )

    monkeypatch.setattr(client, "transact_write_items", refuse)
    monkeypatch.setattr(table, "_client", client)

    with pytest.raises(expected):
        table.save(change())


REMINDER = OwnEvent(
    "late_payment.reminder",
    "in_2",
    at=NOW + timedelta(days=1),
    email=Email(EmailKind.PAYMENT_REMINDER, "Your payment is still open", "Choose a card."),
)
CARD = FailingCard("pm_bad", "sub_1", since=NOW)
NEW_CARD = replace(EVENT, id="evt_card", new_card="pm_good", created=NOW + timedelta(seconds=9))


def save_late_customer(store: AnyStore) -> Customer:
    invoice = make_invoice(2, NOW - timedelta(days=2))
    store.save(change(latest_invoices=(invoice,)))
    saved = store.customer("customer-1", NOW)
    assert saved
    return saved


def test_a_step_of_our_own_is_the_next_version_of_the_customer(store: AnyStore) -> None:
    late = save_late_customer(store)
    a_week_later = replace(late, state=replace(late.state, clock=NOW + timedelta(days=6)))

    store.save_own(own_change(REMINDER, a_week_later, NOW))

    saved = store.customer("customer-1", NOW)
    assert saved
    assert (saved.version, saved.invoice_fingerprints) == (2, late.invoice_fingerprints)
    assert saved.state.access.banner is Banner.READ_ONLY
    entry = store.timeline[-1]
    assert (entry["id"], entry["version"]) == ("late_payment_reminder_in_2", 2)
    assert entry["at"] == (NOW + timedelta(days=1)).isoformat()
    assert entry["event"] == {
        "source": "evergreen",
        "type": "late_payment.reminder",
        "resource_id": "in_2",
        "new_card": False,
    }
    assert entry["invoices"] == []
    assert store.outbox[-1] == entry


def test_a_step_of_our_own_is_only_taken_once(store: AnyStore) -> None:
    store.save_own(own_change(REMINDER, save_late_customer(store), NOW))
    saved = store.customer("customer-1", NOW)
    assert saved

    with pytest.raises(AlreadyDoneError):
        store.save_own(own_change(replace(REMINDER, at=NOW), saved, NOW))

    assert store.customer("customer-1", NOW) == saved


def test_a_step_of_our_own_needs_the_latest_version(store: AnyStore) -> None:
    late = save_late_customer(store)
    second = replace(EVENT, id="evt_2")
    store.receive([second])
    store.save(change(late, second))

    with pytest.raises(OldVersionError):
        store.save_own(own_change(REMINDER, late, NOW))

    assert [entry["version"] for entry in store.timeline] == [1, 2]
    latest = store.customer("customer-1", NOW)
    assert latest
    store.save_own(own_change(REMINDER, latest, NOW))


def test_an_email_is_one_row_in_the_inbox(table: Table) -> None:
    late = save_late_customer(table)
    first = replace(REMINDER, type="late_payment.first_email", at=NOW - timedelta(days=2))
    table.save_own(own_change(REMINDER, late, NOW))
    saved = table.customer("customer-1", NOW)
    assert saved
    table.save_own(own_change(first, saved, NOW))
    saved = table.customer("customer-1", NOW)
    assert saved
    table.save_own(own_change(OwnEvent("late_payment.paid", "in_2", NOW), saved, NOW))

    page = table.newest("customer-1", "INBOX", limit=5)

    assert [email["id"] for email in page.items] == [
        "late_payment_reminder_in_2",
        "late_payment_first_email_in_2",
    ]
    assert page.items[0] == {
        "pk": "CUSTOMER#customer-1",
        "sk": "INBOX#2026-12-23T10:30:00.123456+00:00#late_payment_reminder_in_2",
        "id": "late_payment_reminder_in_2",
        "at": (NOW + timedelta(days=1)).isoformat(),
        "kind": "payment_reminder",
        "subject": "Your payment is still open",
        "text": "Choose a card.",
    }


def test_the_rows_of_a_step_expire_with_the_demo_customer(table: Table) -> None:
    expires = NOW.replace(microsecond=0) + timedelta(hours=24)
    demo = Customer("customer-2", stripe_id="cus_2", clock_id="clock_2", expires_at=expires)
    table.register(demo, NOW)

    table.save_own(own_change(REMINDER, demo, NOW))
    DemoTable(boto3.client("dynamodb"), TABLE).save_failing_card(demo, CARD)

    written = rows("CUSTOMER#customer-2") + rows("OUTBOX#")
    assert len(written) == 8
    assert {int(row["expires_at"]) for row in written} == {int(expires.timestamp())}


def test_a_move_of_the_clock_and_a_failing_card_belong_to_the_customer(table: Table) -> None:
    demo, move = DemoTable(boto3.client("dynamodb"), TABLE), ClockMove(NOW, NOW)
    demo.save_move(CUSTOMER, move)
    demo.save_failing_card(CUSTOMER, CARD)

    assert table.customer("customer-1", NOW) == replace(CUSTOMER, move=move, failing_card=CARD)


@pytest.mark.parametrize(
    ("event", "expected"),
    [
        (NEW_CARD, None),
        (replace(NEW_CARD, new_card="pm_bad"), CARD),
        (replace(NEW_CARD, created=NOW - timedelta(seconds=1)), CARD),
        (replace(NEW_CARD, new_card=None), CARD),
    ],
    ids=["fixed", "the failing card itself", "older card", "no card"],
)
def test_only_a_newer_card_replaces_the_failing_one(
    table: Table, event: StoredEvent, expected: FailingCard | None
) -> None:
    DemoTable(boto3.client("dynamodb"), TABLE).save_failing_card(CUSTOMER, CARD)
    table.receive([event])
    customer = table.customer("customer-1", NOW)
    assert customer

    table.save(change(customer, event))

    saved = table.customer("customer-1", NOW)
    assert saved
    assert saved.failing_card == expected


def test_a_card_that_fails_again_in_the_meantime_is_not_lost(table: Table) -> None:
    demo, again = DemoTable(boto3.client("dynamodb"), TABLE), replace(CARD, since=NOW + DAY)
    demo.save_failing_card(CUSTOMER, CARD)
    table.receive([NEW_CARD])
    read = table.customer("customer-1", NOW)
    assert read
    demo.save_failing_card(CUSTOMER, again)

    with pytest.raises(OldVersionError):
        table.save(change(read, NEW_CARD))

    saved = table.customer("customer-1", NOW)
    assert saved
    assert (saved.version, saved.failing_card) == (0, again)
