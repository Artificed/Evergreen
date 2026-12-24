import json
from collections.abc import Iterable, Mapping
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import pytest
from stripe import HTTPClient, StripeClient

import create_catalog
from evergreen.adapters import stripe_client
from evergreen.adapters.stripe_catalog import PLAN_OF_PRODUCT
from evergreen.domain.plans import PAID_PLANS, PRO, TEAM, Feature


class StoppedError(Exception):
    pass


def listed(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    return {"object": "list", "url": "/v1/list", "has_more": False, "data": list(rows)}


def add(rows: dict[str, dict[str, Any]], kind: str, **fields: object) -> dict[str, Any]:
    row_id = f"{kind}_{len(rows) + 1}"
    rows[row_id] = {"id": row_id, "object": kind, **fields}
    return rows[row_id]


class FakeStripe(HTTPClient):
    name = "fake"

    def __init__(self) -> None:
        super().__init__()
        self.features: dict[str, dict[str, Any]] = {}
        self.products: dict[str, dict[str, Any]] = {}
        self.prices: dict[str, dict[str, Any]] = {}
        self.links: dict[str, dict[str, Any]] = {}
        self.cards: dict[str, dict[str, Any]] = {}
        self.default_cards = add(
            self.cards,
            "payment_method_configuration",
            name="Default",
            active=True,
            is_default=True,
            link={"available": True, "display_preference": {"preference": "on", "value": "on"}},
        )
        self.portals: dict[str, dict[str, Any]] = {}
        self.writes = 0
        self.stop_after: int | None = None

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str] | None,  # noqa: ARG002
        post_data: Any = None,  # noqa: ANN401
        **_: object,
    ) -> tuple[str, int, Mapping[str, str]]:
        if method != "get":
            if self.writes == self.stop_after:
                raise StoppedError
            self.writes += 1
        parts = urlsplit(url)
        fields = dict(parse_qsl(parts.query if method == "get" else post_data or ""))
        match parts.path.removeprefix("/v1/").split("/"):
            case ["entitlements", "features"]:
                answer = self.answer_features(method, fields)
            case ["products", product, "features", *link]:
                answer = self.answer_links(method, product, link, fields)
            case ["products", *product]:
                answer = self.answer_products(method, product, fields)
            case ["prices", *price]:
                answer = self.answer_prices(method, price, fields)
            case ["payment_method_configurations", *cards]:
                answer = self.answer_cards(method, cards, fields)
            case ["billing_portal", "configurations", *portal]:
                answer = self.answer_portals(method, portal, fields)
        return json.dumps(answer), 200, {}

    def answer_features(self, method: str, fields: dict[str, str]) -> dict[str, Any]:
        if method == "get":
            return listed(self.features.values())
        return add(self.features, "feat", **fields)

    def answer_products(
        self, method: str, product: list[str], fields: dict[str, str]
    ) -> dict[str, Any]:
        if method == "get":
            return listed(
                [self.products[fields["ids[0]"]]] if fields["ids[0]"] in self.products else []
            )
        row = self.products.setdefault(product[0] if product else fields["id"], {})
        row.update({"object": "product", **fields, "active": True})
        return row

    def answer_prices(
        self, method: str, price: list[str], fields: dict[str, str]
    ) -> dict[str, Any]:
        if method == "get":
            return listed(
                row
                for row in self.prices.values()
                if row["active"] and row["product"] == fields["product"]
            )
        if price:
            self.prices[price[0]]["active"] = fields["active"] == "true"
            return self.prices[price[0]]
        for row in self.prices.values():
            if row["lookup_key"] == fields["lookup_key"]:
                assert fields["transfer_lookup_key"] == "true"
                row["lookup_key"] = None
        seats = fields.get("transform_quantity[divide_by]")
        return add(
            self.prices,
            "price",
            active=True,
            product=fields["product"],
            currency=fields["currency"],
            unit_amount=int(fields["unit_amount"]),
            recurring={"interval": fields["recurring[interval]"]},
            transform_quantity=seats
            and {"divide_by": int(seats), "round": fields["transform_quantity[round]"]},
            lookup_key=fields["lookup_key"],
        )

    def answer_links(
        self, method: str, product: str, link: list[str], fields: dict[str, str]
    ) -> dict[str, Any]:
        if method == "get":
            return listed(row for row in self.links.values() if row["product"] == product)
        if method == "delete":
            return {**self.links.pop(link[0]), "deleted": True}
        feature = self.features[fields["entitlement_feature"]]
        return add(self.links, "prodft", product=product, entitlement_feature=feature)

    def answer_cards(self, method: str, cards: list[str], fields: dict[str, str]) -> dict[str, Any]:
        if method == "get":
            return listed(self.cards.values())
        if cards:
            wanted = fields["link[display_preference][preference]"]
            self.cards[cards[0]]["link"]["display_preference"] = {
                "preference": wanted,
                "value": wanted,
            }
            return self.cards[cards[0]]
        kind = "payment_method_configuration"
        return add(self.cards, kind, active=True, is_default=False, **fields)

    def answer_portals(
        self, method: str, portal: list[str], fields: dict[str, str]
    ) -> dict[str, Any]:
        if method == "get":
            assert fields["active"] == "true"
            return listed(self.portals.values())
        features: dict[str, dict[str, Any]] = {}
        for name, value in fields.items():
            if name.startswith("features["):
                feature, setting = name.removeprefix("features[").rstrip("]").split("][")
                features.setdefault(feature, {})[setting] = (
                    value == "true" if setting == "enabled" else value
                )
        if portal:
            self.portals[portal[0]]["features"].update(features)
            return self.portals[portal[0]]
        return add(
            self.portals,
            "bpc",
            name=fields["name"],
            features={**features, "browser_binding": {"enabled": False}},
            metadata={"used_by": fields["metadata[used_by]"]},
        )

    def features_of(self, product: str) -> set[str]:
        return {
            link["entitlement_feature"]["lookup_key"]
            for link in self.links.values()
            if link["product"] == product
        }


@pytest.fixture
def server() -> FakeStripe:
    return FakeStripe()


@pytest.fixture
def stripe(server: FakeStripe) -> StripeClient:
    return stripe_client.connect("sk_test_fake", http_client=server)


def test_an_empty_sandbox_gets_every_plan(server: FakeStripe, stripe: StripeClient) -> None:
    create_catalog.create_catalog(stripe)

    assert set(server.products) == set(PLAN_OF_PRODUCT)
    assert {price["lookup_key"]: price["unit_amount"] for price in server.prices.values()} == {
        "evergreen_pro_monthly": 1000,
        "evergreen_team_monthly": 3000,
    }
    for product, plan in PLAN_OF_PRODUCT.items():
        assert server.features_of(product) == plan.features


def test_team_is_sold_in_steps_of_five_seats(server: FakeStripe, stripe: StripeClient) -> None:
    create_catalog.create_catalog(stripe)

    steps = {price["product"]: price["transform_quantity"] for price in server.prices.values()}
    assert steps == {
        "evergreen_pro": None,
        "evergreen_team": {"divide_by": 5, "round": "up"},
    }


def test_a_second_run_changes_nothing(
    server: FakeStripe, stripe: StripeClient, capsys: pytest.CaptureFixture[str]
) -> None:
    create_catalog.create_catalog(stripe)
    writes = server.writes
    capsys.readouterr()

    create_catalog.create_catalog(stripe)

    assert server.writes == writes
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("writes", range(15))
def test_a_run_that_stopped_anywhere_is_finished_by_the_next_one(
    server: FakeStripe, stripe: StripeClient, writes: int
) -> None:
    server.stop_after = writes
    with pytest.raises(StoppedError):
        create_catalog.create_catalog(stripe)
    server.stop_after = None

    create_catalog.create_catalog(stripe)

    assert server.writes == 15
    assert len(server.portals) == 1
    assert len(server.prices) == len(PAID_PLANS)
    assert server.features_of("evergreen_pro") == PRO.features
    assert server.features_of("evergreen_team") == TEAM.features


def test_a_new_amount_replaces_the_old_price(server: FakeStripe, stripe: StripeClient) -> None:
    create_catalog.create_catalog(stripe)
    old = next(price for price in server.prices.values() if price["product"] == "evergreen_pro")
    old["unit_amount"] = 900

    create_catalog.create_catalog(stripe)

    [new] = [
        price
        for price in server.prices.values()
        if price["active"] and price["product"] == "evergreen_pro"
    ]
    assert (new["unit_amount"], new["lookup_key"]) == (1000, "evergreen_pro_monthly")
    assert (old["active"], old["lookup_key"]) == (False, None)


def test_a_sandbox_that_was_changed_by_hand_is_put_right(
    server: FakeStripe, stripe: StripeClient
) -> None:
    create_catalog.create_catalog(stripe)
    server.products["evergreen_pro"].update(name="Pro 2", active=False)
    add(
        server.links,
        "extra",
        product="evergreen_pro",
        entitlement_feature={"id": "feat_x", "lookup_key": Feature.API_ACCESS},
    )

    create_catalog.create_catalog(stripe)

    assert server.products["evergreen_pro"]["name"] == "Pro"
    assert server.products["evergreen_pro"]["active"] is True
    assert server.features_of("evergreen_pro") == PRO.features


def test_the_command_needs_a_sandbox_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STRIPE_API_KEY", "sk_live_1")

    with pytest.raises(SystemExit, match="isn't a sandbox key"):
        create_catalog.main()


def test_the_portal_only_changes_cards_and_shows_invoices(
    server: FakeStripe, stripe: StripeClient
) -> None:
    add(server.portals, "bpc", name="Default", features={}, metadata={})

    create_catalog.create_catalog(stripe)

    [portal] = [portal for portal in server.portals.values() if portal["metadata"]]
    enabled = {name for name, feature in portal["features"].items() if feature["enabled"]}
    assert enabled == {"invoice_history", "payment_method_update"}


def test_the_portal_only_accepts_cards(
    server: FakeStripe, stripe: StripeClient, capsys: pytest.CaptureFixture[str]
) -> None:
    create_catalog.create_catalog(stripe)
    [portal] = server.portals.values()
    _, cards = server.cards.values()
    only_cards = {"enabled": True, "payment_method_configuration": cards["id"]}
    assert portal["features"]["payment_method_update"] == only_cards
    assert [name for name in cards if "preference" in name] == [
        "card[display_preference][preference]"
    ]
    portal["features"]["payment_method_update"] = {"enabled": True}
    capsys.readouterr()

    create_catalog.create_catalog(stripe)

    assert portal["features"]["payment_method_update"] == only_cards
    assert capsys.readouterr().out == "Updated the customer portal.\n"
    assert len(server.cards) == 2


def test_nobody_is_asked_for_a_phone_number(
    server: FakeStripe, stripe: StripeClient, capsys: pytest.CaptureFixture[str]
) -> None:
    link = server.default_cards["link"]
    create_catalog.create_catalog(stripe)
    assert link["display_preference"]["preference"] == "off"
    link["display_preference"] = {"preference": "none", "value": "on"}
    capsys.readouterr()

    create_catalog.create_catalog(stripe)

    assert link["display_preference"]["preference"] == "off"
    assert capsys.readouterr().out == "Turned off Link in the default settings.\n"


def test_a_portal_that_someone_changed_is_set_back(
    server: FakeStripe, stripe: StripeClient, capsys: pytest.CaptureFixture[str]
) -> None:
    create_catalog.create_catalog(stripe)
    [portal] = server.portals.values()
    portal["features"]["subscription_cancel"]["enabled"] = True
    capsys.readouterr()

    create_catalog.create_catalog(stripe)

    assert not portal["features"]["subscription_cancel"]["enabled"]
    assert capsys.readouterr().out == "Updated the customer portal.\n"
