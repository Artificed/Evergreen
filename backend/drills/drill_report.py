import argparse
import json
import sys
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from statistics import quantiles
from time import monotonic, sleep
from typing import TYPE_CHECKING, Any

import boto3
from shoppers import Shopper, everybody

from evergreen.adapters.table_rows import from_row

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient
    from mypy_boto3_sqs import SQSClient

EVENTS_EACH = 5
IN_TIME_SECONDS = 60
PAUSE_SECONDS = 10
QUIET_LOOKS = 3
RECEIPT_PAUSE_SECONDS = 30
RECEIPT_SECONDS = 300
SEGMENTS = 8
FIELDS = ("pk", "sk", "received_at", "done_at", "plan", "features", "subscription")
WAITING: Any = [
    "ApproximateNumberOfMessages",
    "ApproximateNumberOfMessagesDelayed",
    "ApproximateNumberOfMessagesNotVisible",
]

type Record = dict[str, Any]


@dataclass
class Found:
    seconds: list[float] = field(default_factory=list)
    not_applied: int = 0
    customers: dict[str, Record] = field(default_factory=dict)
    changes: Counter[str] = field(default_factory=Counter)
    receipts: Counter[str] = field(default_factory=Counter)


@dataclass(frozen=True)
class Judged:
    wrong_plan: int
    wrong_changes: int
    wrong_receipts: int


def waiting(sqs: SQSClient, queue: str) -> int:
    url = sqs.get_queue_url(QueueName=queue)["QueueUrl"]
    counts = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=WAITING)["Attributes"]
    return sum(map(int, counts.values()))


def wait_until_empty(sqs: SQSClient, queue: str, minutes: float) -> float:
    started = last_busy = monotonic()
    quiet = 0
    while quiet < QUIET_LOOKS:
        if waiting(sqs, queue):
            quiet, last_busy = 0, monotonic()
        else:
            quiet += 1
        if monotonic() - started > minutes * 60:
            break
        sleep(PAUSE_SECONDS)
    return last_busy - started


def scan(dynamodb: DynamoDBClient, table: str, segment: int) -> Iterator[Record]:
    pages = dynamodb.get_paginator("scan").paginate(
        TableName=table,
        Segment=segment,
        TotalSegments=SEGMENTS,
        ProjectionExpression=", ".join(f"#{name}" for name in FIELDS),
        ExpressionAttributeNames={f"#{name}": name for name in FIELDS},
    )
    for page in pages:
        yield from map(from_row, page["Items"])


def add(found: Found, row: Record, run: int) -> None:
    kind, _, name = row["pk"].partition("#")
    sort = row["sk"]
    if kind == "EVENT" and name.startswith(f"evt_drill{run}x"):
        if "done_at" in row:
            times = (datetime.fromisoformat(row[moment]) for moment in ("done_at", "received_at"))
            done, received = times
            found.seconds.append((done - received).total_seconds())
        else:
            found.not_applied += 1
    elif kind == "CUSTOMER" and name.startswith(f"drill-{run}-"):
        if sort in {"NOW#ACCESS", "NOW#SUBSCRIPTION"}:
            found.customers.setdefault(name, {})[sort] = row
        found.changes[name] += sort.startswith("TIMELINE#") and "#evt_" in sort
        found.receipts[name] += sort.startswith("INBOX#")


def read(dynamodb: DynamoDBClient, table: str, run: int) -> Found:
    found = Found()
    with ThreadPoolExecutor(SEGMENTS) as pool:
        for rows in pool.map(lambda each: list(scan(dynamodb, table, each)), range(SEGMENTS)):
            for row in rows:
                add(found, row, run)
    return found


def read_when_receipts_are_there(
    dynamodb: DynamoDBClient, table: str, run: int, shoppers: int
) -> Found:
    until = monotonic() + RECEIPT_SECONDS
    found = read(dynamodb, table, run)
    while found.receipts.total() < shoppers and monotonic() < until:
        sleep(RECEIPT_PAUSE_SECONDS)
        found = read(dynamodb, table, run)
    return found


def has_the_right_plan(shopper: Shopper, rows: Record) -> bool:
    if not rows:
        return False
    access, subscription = rows["NOW#ACCESS"], rows["NOW#SUBSCRIPTION"]["subscription"]
    return (
        access["plan"] == subscription["plan"] == shopper.plan.id
        and subscription["seats"] == shopper.seats
        and set(access["features"]) == shopper.plan.features
    )


def judge(found: Found, run: int, shoppers: int) -> Judged:
    known = list(everybody(run, shoppers))
    return Judged(
        wrong_plan=sum(not has_the_right_plan(e, found.customers.get(e.id, {})) for e in known),
        wrong_changes=sum(found.changes[each.id] != EVENTS_EACH for each in known),
        wrong_receipts=sum(found.receipts[each.id] != 1 for each in known),
    )


def time_table(found: Found, sent: Record) -> Iterator[str]:
    cuts = quantiles(found.seconds, n=100) if len(found.seconds) > 1 else [0.0] * 99
    times = sent["milliseconds"]
    yield "| | Median | 95% | 99% | Longest |"
    yield "| --- | --- | --- | --- | --- |"
    yield (
        "| Webhook answered | "
        + " | ".join(f"{times[name]:,.0f} ms" for name in ("median", "p95", "p99", "longest"))
        + " |"
    )
    applied = (cuts[49], cuts[94], cuts[98], max(found.seconds, default=0))
    yield "| Event applied | " + " | ".join(f"{each:,.1f} s" for each in applied) + " |"


def problems(found: Found, judged: Judged, sent: Record, dead: int) -> Iterator[str]:
    stored = len(found.seconds) + found.not_applied
    counts = {
        "webhooks weren't accepted": sent["lost"],
        "accepted events are missing": max(0, sent["accepted"] - stored),
        "events weren't applied": found.not_applied,
        "messages are in the dead-letter queue": dead,
        "customers don't have the plan they paid for": judged.wrong_plan,
        "customers have an event twice or not at all": judged.wrong_changes,
        "customers didn't get exactly one receipt": judged.wrong_receipts,
    }
    return (f"- {count:,} {what}" for what, count in counts.items() if count)


def report(found: Found, sent: Record, wrong: list[str], waited: float) -> str:
    applied = len(found.seconds)
    in_time = sum(each <= IN_TIME_SECONDS for each in found.seconds) / max(applied, 1)
    summary = (
        f"{sent['rate']} webhooks a second for {sent['seconds']} seconds: "
        f"{1 - sent['failed'] / sent['requests']:.2%} got a 200, "
        f"{sent['accepted']:,} accepted, {applied:,} applied, {in_time:.2%} of them within "
        f"{IN_TIME_SECONDS} seconds. The queue was empty {waited:,.0f} seconds after the last one."
    )
    good = ["Every customer has the right plan, each event once and one receipt."]
    return "\n".join([summary, "", *time_table(found, sent), "", *(wrong or good)])


def main() -> None:
    parser = argparse.ArgumentParser(description="Check what a drill did to its customers.")
    parser.add_argument("environment", help="like pr-0")
    parser.add_argument("run", type=int, help="the minute in which the drill started")
    parser.add_argument("shoppers", type=int, help="how many customers signed up")
    parser.add_argument("sent", type=Path, help="the summary that k6 wrote")
    parser.add_argument("--minutes", type=float, default=20, help="how long to wait for the queue")
    arguments = parser.parse_args()
    name, run = f"evergreen-{arguments.environment}", arguments.run
    sqs = boto3.client("sqs")
    after = wait_until_empty(sqs, f"{name}-events.fifo", arguments.minutes)
    dynamodb = boto3.client("dynamodb")
    found = read_when_receipts_are_there(dynamodb, f"{name}-app", run, arguments.shoppers)
    sent = json.loads(arguments.sent.read_text())
    dead = waiting(sqs, f"{name}-events-dead-letters.fifo")
    wrong = list(problems(found, judge(found, run, arguments.shoppers), sent, dead))
    print(report(found, sent, wrong, after))
    sys.exit(bool(wrong))


if __name__ == "__main__":
    main()
