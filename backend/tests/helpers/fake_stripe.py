import json
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from threading import Lock
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from stripe import APIConnectionError, HTTPClient

from evergreen.adapters.stripe_billing import PORTAL
from evergreen.domain.invoices import charged
from evergreen.domain.plans import PRO, TEAM, Plan

DAY = 86400
PRICES = {"price_pro": PRO, "price_team": TEAM}

type Row = dict[str, Any]
type Lines = list[tuple[str, int]]


@dataclass(frozen=True)
class Asked:
    method: str
    path: str
    fields: dict[str, str]
    key: str | None = None


class RefusedError(Exception):
    def __init__(self, status: int, **error: Any) -> None:  # noqa: ANN401
        super().__init__(status)
        self.status = status
        self.error = error


def fail_with(error: Exception) -> Callable[[Asked], None]:
    def fail(_: Asked) -> None:
        raise error

    return fail


def lose_answers(asked: Asked) -> None:
    if asked.method == "post":
        raise ConnectionError


def missing() -> RefusedError:
    return RefusedError(404, type="invalid_request_error", code="resource_missing")


def listed(rows: Iterable[Row]) -> Row:
    return {"object": "list", "url": "/v1/list", "has_more": False, "data": list(rows)}


def pairs(row: Row) -> Iterator[tuple[str, str]]:
    return ((name, value) for name, value in row.items() if isinstance(value, str))


def monthly(plan: Plan, quantity: int) -> int:
    return plan.monthly_cents * -(-quantity // plan.seats_per_price)


def line_items(lines: Lines) -> Row:
    return listed(
        {"object": "line_item", "description": text, "amount": amount} for text, amount in lines
    )


@dataclass
class FakeStripe(HTTPClient):
    name = "fake"
    asked: list[Asked] = field(default_factory=list)
    clocks: dict[str, Row] = field(default_factory=dict)
    customers: dict[str, Row] = field(default_factory=dict)
    cards: dict[str, Row] = field(default_factory=dict)
    invoices: dict[str, Row] = field(default_factory=dict)
    credit_notes: dict[str, Row] = field(default_factory=dict)
    sessions: dict[str, Row] = field(default_factory=dict)
    subscriptions: dict[str, Row] = field(default_factory=dict)
    answers: dict[str, tuple[Row, Row]] = field(default_factory=dict)
    failures: dict[str, RefusedError] = field(default_factory=dict)
    prices: list[str] = field(default_factory=lambda: ["pro", "team"])
    portals: list[Row] = field(
        default_factory=lambda: [
            {"id": "bpc_other", "object": "billing_portal.configuration", "metadata": {}},
            {"id": "bpc_ours", "object": "billing_portal.configuration", "metadata": dict(PORTAL)},
        ]
    )
    card_works: bool = True
    month_left: float = 1
    before: Callable[[Asked], None] = lambda _: None
    after: Callable[[Asked], None] = lambda _: None
    lock: Any = field(default_factory=Lock)

    def __post_init__(self) -> None:
        super().__init__()

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str] | None,
        post_data: Any = None,  # noqa: ANN401
        **_: object,
    ) -> tuple[str, int, Mapping[str, str]]:
        parts = urlsplit(url)
        form = parts.query if method == "get" else post_data or ""
        fields = dict(parse_qsl(form, keep_blank_values=True))
        key = {name.lower(): value for name, value in (headers or {}).items()}.get(
            "idempotency-key"
        )
        asked = Asked(method, parts.path.removeprefix("/v1/"), fields, key)
        with self.lock:
            self.asked.append(asked)
        try:
            if key in self.failures:
                raise self.failures[key]
            self.before(asked)
            with self.lock:
                answer = json.dumps(self.once(asked))
            self.after(asked)
        except RefusedError as error:
            if key and error.status >= 500:
                self.failures[key] = error
            return json.dumps({"error": error.error}), error.status, {"request-id": "req_fake"}
        except ConnectionError as error:
            raise APIConnectionError(f"(Network error: {error})") from error  # type: ignore[no-untyped-call]
        return answer, 200, {"request-id": "req_fake"}

    def once(self, asked: Asked) -> Row:
        if asked.method != "post" or asked.key is None:
            return self.answer(asked)
        if asked.key in self.answers:
            fields, answer = self.answers[asked.key]
            assert fields == asked.fields
            return answer
        answer = self.answer(asked)
        self.answers[asked.key] = (asked.fields, json.loads(json.dumps(answer)))
        return answer

    def answer(self, asked: Asked) -> Row:
        kind, *rest = asked.path.split("/")
        answer: Row = getattr(self, f"answer_{kind}")(asked.method, rest, asked.fields)
        return answer

    def answer_prices(self, _method: str, _path: list[str], fields: dict[str, str]) -> Row:
        wanted = fields["lookup_keys[0]"]
        found = [plan for plan in self.prices if wanted == f"evergreen_{plan}_monthly"]
        return listed([{"id": f"price_{plan}", "object": "price"} for plan in found])

    def answer_entitlements(self, *_: object) -> Row:
        return listed([])

    def answer_customers(self, _method: str, path: list[str], fields: dict[str, str]) -> Row:
        if not path:
            return self.add(self.customers, "cus", "customer", fields)
        if path[1:] == ["payment_methods"]:
            return listed(self.of_customer(self.cards, path[0]))
        customer = self.customers[path[0]]
        if card := fields.get("invoice_settings[default_payment_method]"):
            customer["card"] = card
            self.card_works = self.cards.get(card, {}).get("card") != {"last4": "0341"}
        if experiment := fields.get("metadata[experiment_id]"):
            customer["experiment_id"] = experiment
        return {"id": path[0], "object": "customer", "balance": -self.credit(path[0])}

    def answer_payment_methods(self, _method: str, path: list[str], fields: dict[str, str]) -> Row:
        last4 = {"pm_card_chargeCustomerFail": "0341", "pm_card_visa": "4242"}[path[0]]
        return self.add(self.cards, "pm", "payment_method", {**fields, "card": {"last4": last4}})

    def answer_billing_portal(self, method: str, _path: list[str], fields: dict[str, str]) -> Row:
        if method == "get":
            return listed(self.portals)
        url = f"https://billing.stripe.com/p/session/{fields['customer']}"
        return {"id": "bps_1", "object": "billing_portal.session", "url": url}

    def answer_subscriptions(self, method: str, path: list[str], fields: dict[str, str]) -> Row:
        if method == "post" and path:
            return self.update(path[0], fields)
        if method == "post":
            plan, seats = PRICES[fields["items[0][price]"]], int(fields["items[0][quantity]"])
            row = self.subscribe(fields["customer"], plan, seats)
            self.bill(row, [(plan.name, monthly(plan, seats))])
            return row
        if clock := fields.get("test_clock"):
            on_it = {id_ for id_, row in self.customers.items() if row.get("test_clock") == clock}
            return listed(row for row in self.subscriptions.values() if row["customer"] in on_it)
        rows = self.of_customer(self.subscriptions, fields["customer"])
        return listed({**row, "latest_invoice": self.newest_invoice(row)} for row in rows)

    def answer_credit_notes(self, method: str, _path: list[str], fields: dict[str, str]) -> Row:
        invoice = fields["invoice"]
        made = [note for note in self.credit_notes.values() if note["invoice"] == invoice]
        if method == "get":
            return listed(made)
        given_back = sum(int(note["refund_amount"]) for note in made)
        paid = self.invoices[invoice]["amount_paid"]
        if fields["amount"] != fields["refund_amount"] or given_back + int(fields["amount"]) > paid:
            raise RefusedError(400, type="invalid_request_error")
        note = self.add(self.credit_notes, "cn", "credit_note", fields)
        note["metadata"] = {"question_id": fields["metadata[question_id]"]}
        back = given_back + int(fields["amount"])
        self.invoices[invoice]["post_payment_credit_notes_amount"] = back
        return note

    def answer_invoices(self, method: str, path: list[str], fields: dict[str, str]) -> Row:
        match [method, *path]:
            case ["get"]:
                wanted = {(name, value) for name, value in fields.items() if name != "limit"}
                found = [row for row in self.invoices.values() if wanted <= {*pairs(row)}]
                return listed(reversed(found))
            case ["get", invoice_id]:
                return self.invoices[invoice_id]
            case ["post", "create_preview"]:
                return self.preview(fields)
            case ["post"]:
                draft = self.charge(fields["customer"], [], "manual")
                draft["status"] = "draft"
                return draft
            case ["post", invoice_id, "add_lines"]:
                line = (fields["lines[0][description]"], int(fields["lines[0][amount]"]))
                self.invoices[invoice_id]["lines"] = line_items([line])
            case ["post", invoice_id, "finalize"]:
                draft = self.invoices.pop(invoice_id)
                lines = [(line["description"], line["amount"]) for line in draft["lines"]["data"]]
                return self.charge(draft["customer"], lines, "manual")
            case ["post", invoice_id, "pay"]:
                invoice = self.invoices[invoice_id]
                if invoice["status"] != "open":
                    raise RefusedError(400, type="invalid_request_error")
                if not self.card_works:
                    raise RefusedError(402, type="card_error", code="card_declined")
                invoice["status"] = "paid"
        return self.invoices[path[0]]

    def add(self, rows: dict[str, Row], prefix: str, kind: str, fields: Row) -> Row:
        row_id = f"{prefix}_{len(rows) + 1}"
        rows[row_id] = {**fields, "id": row_id, "object": kind, "created": int(time.time())}
        return rows[row_id]

    def of_customer(self, rows: dict[str, Row], customer: str) -> list[Row]:
        found = [row for row in rows.values() if row["customer"] == customer]
        return sorted(found, key=lambda row: int(row["created"]), reverse=True)

    def answer_test_helpers(self, method: str, path: list[str], fields: dict[str, str]) -> Row:
        clock = path[1:]
        if not clock:
            if method == "get":
                return listed(self.clocks.values())
            row = self.add(self.clocks, "clock", "test_helpers.test_clock", fields)
            row |= {"frozen_time": int(fields["frozen_time"]), "status": "ready"}
            return row
        if clock[0] not in self.clocks:
            raise missing()
        if method == "delete":
            del self.clocks[clock[0]]
            return {"id": clock[0], "object": "test_helpers.test_clock", "deleted": True}
        row = self.clocks[clock[0]]
        if clock[1:] == ["advance"]:
            if row["status"] == "advancing":
                raise RefusedError(429, type="invalid_request_error")
            row |= {"status": "advancing", "moves_to": int(fields["frozen_time"])}
        return row

    def arrive(self, clock_id: str) -> None:
        clock = self.clocks[clock_id]
        clock |= {"status": "ready", "frozen_time": clock.pop("moves_to")}

    def answer_checkout(self, method: str, path: list[str], fields: dict[str, str]) -> Row:
        session = path[1:]
        match [method, *session]:
            case ["get"]:
                found = self.of_customer(self.sessions, fields["customer"])
                return listed(row for row in found if row["status"] == fields["status"])
            case ["post"]:
                row = self.add(self.sessions, "cs_test", "checkout.session", fields)
                row |= {
                    "expires_at": int(fields["expires_at"]),
                    "status": "open",
                    "url": f"https://checkout.stripe.com/c/pay/{row['id']}",
                }
                return row
            case ["post", session_id, "expire"]:
                if self.sessions[session_id]["status"] != "open":
                    raise RefusedError(400, type="invalid_request_error")
                self.sessions[session_id]["status"] = "expired"
        return self.sessions[session[0]]

    def subscribe(
        self,
        customer: str,
        plan: Plan = PRO,
        quantity: int = 1,
        **more: Any,  # noqa: ANN401
    ) -> Row:
        now = int(time.time())
        clock = self.customers.get(customer, {}).get("test_clock")
        row = self.add(self.subscriptions, "sub", "subscription", {"customer": customer})
        price = next(price for price, known in PRICES.items() if known is plan)
        row |= {
            "status": "active",
            "cancel_at": None,
            "cancellation_details": {"reason": None},
            "ended_at": None,
            "trial_end": None,
            "test_clock": self.clocks.get(clock or ""),
            "latest_invoice": f"in_{len(self.subscriptions)}",
            "pending_update": None,
            "default_payment_method": None,
            "items": listed(
                [
                    {
                        "id": f"si_{row['id']}",
                        "object": "subscription_item",
                        "current_period_start": now,
                        "current_period_end": now + 30 * DAY,
                        "price": {
                            "id": price,
                            "object": "price",
                            "product": f"evergreen_{plan.id}",
                        },
                        "quantity": quantity,
                    }
                ]
            ),
            **more,
        }
        return row

    def update(self, subscription_id: str, fields: dict[str, str]) -> Row:
        row = self.subscriptions.get(subscription_id)
        if row is None:
            raise missing()
        [item] = row["items"]["data"]
        if cancel := fields.get("cancel_at_period_end"):
            row["cancel_at"] = item["current_period_end"] if cancel == "true" else None
        if "default_payment_method" in fields:
            row["default_payment_method"] = fields["default_payment_method"] or None
        if "items[0][price]" not in fields:
            return row
        assert fields["items[0][id]"] == item["id"]
        price, seats = fields["items[0][price]"], int(fields["items[0][quantity]"])
        lines = self.lines_of_a_change(row, price, seats, fields.get("trial_end"))
        if amount := fields.get("add_invoice_items[0][price_data][unit_amount]"):
            assert fields["add_invoice_items[0][price_data][product]"] == "evergreen_refunded"
            lines.append(("Already refunded", int(amount)))
        if row["pending_update"]:
            self.invoices[row["latest_invoice"]]["status"] = "void"
            row["pending_update"] = None
        invoice = self.bill(row, lines, "subscription_update")
        if invoice["status"] == "open":
            row["pending_update"] = {"expires_at": int(time.time()) + 23 * 3600}
            return {**row, "latest_invoice": invoice}
        product = f"evergreen_{PRICES[price].id}"
        item |= {"price": {"id": price, "object": "price", "product": product}, "quantity": seats}
        if fields.get("trial_end") == "now":
            row |= {"status": "active", "trial_end": None}
        return {**row, "latest_invoice": invoice}

    def newest_invoice(self, subscription: Row) -> Row:
        newest = subscription["latest_invoice"]
        unknown = {"id": newest, "object": "invoice", "automatically_finalizes_at": None}
        return self.invoices.get(newest, unknown)

    def credit(self, customer: str) -> int:
        return sum(
            row["amount_due"] - row["total"]
            for row in self.invoices.values()
            if row.get("customer") == customer and row["status"] != "void"
        )

    def bill(self, subscription: Row, lines: Lines, reason: str = "subscription_create") -> Row:
        invoice = self.charge(subscription["customer"], lines, reason)
        invoice["parent"] = {"subscription_details": {"subscription": subscription["id"]}}
        subscription["latest_invoice"] = invoice["id"]
        return invoice

    def charge(self, customer: str, lines: Lines, reason: str) -> Row:
        number = len(self.invoices) + 1
        total = sum(amount for _, amount in lines)
        due = charged(total - self.credit(customer))
        paid, now = self.card_works or not due, int(time.time())
        invoice: Row = {
            "id": f"in_{number}",
            "object": "invoice",
            "customer": customer,
            "number": f"EVER-{number:04}",
            "parent": None,
            "status": "paid" if paid else "open",
            "status_details": None,
            "status_transitions": {"finalized_at": now, "paid_at": now if paid else None},
            "automatically_finalizes_at": None,
            "billing_reason": reason,
            "currency": "usd",
            "total": total,
            "amount_due": due,
            "amount_paid": due if paid else 0,
            "post_payment_credit_notes_amount": 0,
            "lines": line_items(lines),
            "hosted_invoice_url": "https://invoice.stripe.com/i/pay-the-change",
            "invoice_pdf": f"https://pay.stripe.com/invoice/in_{number}/pdf",
        }
        self.invoices[invoice["id"]] = invoice
        return invoice

    def start_a_month(self, subscription: Row, finalizes_at: int) -> None:
        invoice = self.bill(subscription, [("Pro", 1000)], "subscription_cycle")
        invoice |= {
            "status": "draft",
            "subscription": subscription["id"],
            "status_transitions": {"finalized_at": None, "paid_at": None},
            "automatically_finalizes_at": finalizes_at,
        }

    def lines_of_a_change(
        self, subscription: Row, price: str, seats: int, trial_end: str | None
    ) -> Lines:
        [item] = subscription["items"]["data"]
        old = 0 if trial_end == "now" else monthly(PRICES[item["price"]["id"]], item["quantity"])
        lines = [("Unused time", -old), ("Remaining time", monthly(PRICES[price], seats))]
        return [(text, round(amount * self.month_left)) for text, amount in lines if amount]

    def preview(self, fields: dict[str, str]) -> Row:
        row = self.subscriptions[fields["subscription"]]
        assert row["customer"] == fields["customer"]
        details = "subscription_details"
        lines = self.lines_of_a_change(
            row,
            fields[f"{details}[items][0][price]"],
            int(fields[f"{details}[items][0][quantity]"]),
            fields.get(f"{details}[trial_end]"),
        )
        if amount := fields.get("invoice_items[0][amount]"):
            lines.append((fields["invoice_items[0][description]"], int(amount)))
        total, credit = sum(amount for _, amount in lines), self.credit(fields["customer"])
        return {
            "id": "upcoming_in_1",
            "object": "invoice",
            "currency": "usd",
            "total": total,
            "starting_balance": -credit,
            "amount_due": max(total - credit, 0),
            "lines": line_items(lines),
        }
