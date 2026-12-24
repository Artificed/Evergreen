from collections.abc import Container
from datetime import datetime
from random import Random

import boto3
from hypothesis import Phase, event, given, settings
from moto import mock_aws
from simulated_stripe import CLOCK, CUSTOMER
from tables import TABLE, Table, create_table, read_rows
from test_any_order import CUSTOMER_1, Run, clocks, histories, randoms

from evergreen.adapters.comparison_table import ComparisonTable
from evergreen.domain.customers import Customer, next_state
from evergreen.domain.reconciliation import Difference
from evergreen.processor.process import process
from evergreen.reconciler.compare import Comparison, Suspect

ABOUT_THE_CUSTOMER = {"CUSTOMER#customer-1", f"STRIPE#{CUSTOMER}", f"STRIPE#{CLOCK}"}


class NoUnknownSubscribers:
    def unknown(self, _known: Container[str], _now: datetime) -> list[Customer]:
        return []


def lose_some_events(run: Run, random: Random) -> None:
    while run.actions:
        delivered = run.received
        run.act()
        for sent in run.stripe.events[delivered:]:
            if random.randrange(3):
                process(sent.id, run.store, run.stripe, run.clock)


def lose_some_rows(random: Random) -> None:
    client = boto3.client("dynamodb")
    for row in read_rows():
        if row["pk"] in ABOUT_THE_CUSTOMER and random.randrange(4) == 0:
            client.delete_item(
                TableName=TABLE, Key={name: {"S": row[name]} for name in ("pk", "sk")}
            )


@settings(max_examples=40, phases=[Phase.generate])
@given(history=histories, clock_id=clocks, random=randoms)
def test_a_comparison_repairs_whatever_got_lost(
    history: list[str], clock_id: str | None, random: Random
) -> None:
    with mock_aws():
        create_table()
        run = Run(history, Table(), clock_id)
        suspect = Suspect("customer-1", lost=run.customer)
        lose_some_events(run, random)
        lose_some_rows(random)
        table = ComparisonTable(boto3.client("dynamodb"), TABLE)
        comparison = Comparison(run.stripe, NoUnknownSubscribers(), table, run.clock)

        found = comparison.check(suspect)
        if isinstance(found, Suspect):
            found = comparison.check(found)
            assert isinstance(found, Difference)

        event("something was lost" if found else "nothing was lost")
        latest = run.stripe.latest(CUSTOMER_1)
        assert run.access() == next_state(latest, run.stripe.clock()).access
        assert run.store.invoice_statuses == {
            each.id: each.status.value for each in latest.invoices
        }
        assert comparison.check(suspect) is None
