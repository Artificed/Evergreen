from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from memory_store import MemoryStore
from saved_customers import DAY, NOW, make_customer

from evergreen.domain.changes import Change, OldVersionError, OwnEvent
from evergreen.domain.customers import Customer
from evergreen.own_events import TRIES, SaveOutcome, save_own_event

CUSTOMER = make_customer()
PAID = OwnEvent("late_payment.paid", "in_1", NOW)


@pytest.fixture
def store() -> MemoryStore:
    store = MemoryStore()
    store.register(CUSTOMER, NOW)
    return store


def decide(customer: Customer, now: datetime) -> OwnEvent:
    return replace(PAID, at=now + timedelta(days=customer.version))


def clock() -> datetime:
    return NOW


def test_an_own_event_is_saved_once(store: MemoryStore) -> None:
    first = save_own_event(CUSTOMER.id, decide, store, clock)
    second = save_own_event(CUSTOMER.id, decide, store, clock)

    assert (first.outcome, second.outcome) == (SaveOutcome.SAVED, SaveOutcome.REPEAT)
    assert [entry["id"] for entry in store.timeline] == ["late_payment_paid_in_1"]


def test_an_own_event_is_decided_again_when_the_customer_changed(
    store: MemoryStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    save, other = store.save_own, OwnEvent("late_payment.reminder", "in_1", NOW)

    def change_first(change: Change[OwnEvent]) -> None:
        monkeypatch.setattr(store, "save_own", save)
        save_own_event(CUSTOMER.id, lambda _customer, _now: other, store, clock)
        save(change)

    monkeypatch.setattr(store, "save_own", change_first)

    result = save_own_event(CUSTOMER.id, decide, store, clock)

    assert result.outcome is SaveOutcome.SAVED
    assert store.own_events["late_payment_paid_in_1"].at == NOW + DAY


def test_a_customer_who_keeps_changing_is_left_to_the_next_try(
    store: MemoryStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    tries = []

    def refuse(_: object) -> None:
        tries.append(1)
        raise OldVersionError

    monkeypatch.setattr(store, "save_own", refuse)

    with pytest.raises(OldVersionError):
        save_own_event(CUSTOMER.id, decide, store, clock)
    assert len(tries) == TRIES


def test_nothing_happens_for_a_customer_who_is_gone(store: MemoryStore) -> None:
    result = save_own_event(CUSTOMER.id, decide, store, lambda: NOW + DAY)

    assert (result.outcome, result.change) == (SaveOutcome.NO_CUSTOMER, None)
    assert store.timeline == []
