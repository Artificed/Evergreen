from typing import TYPE_CHECKING, Any

from evergreen.adapters.stripe_billing import (
    PORTAL,
    REFUNDED_PRODUCT,
    find_portal,
    price_key,
    product_id,
)
from evergreen.adapters.stripe_client import connect
from evergreen.domain.plan_changes import ALREADY_REFUNDED
from evergreen.domain.plans import PAID_PLANS, Feature, Plan
from stripe_keys import ask_for_key

if TYPE_CHECKING:
    from stripe import Price, StripeClient
    from stripe.params import PriceCreateParams

FEATURE_NAMES = {
    Feature.ANALYTICS: "Analytics",
    Feature.API_ACCESS: "API access",
    Feature.EXPORT: "Export",
}
CARDS = "Evergreen cards"
PORTAL_PARTS = {
    "customer_update": False,
    "invoice_history": True,
    "payment_method_update": True,
    "subscription_cancel": False,
    "subscription_pause": False,
    "subscription_update": False,
}


def save_features(stripe: StripeClient) -> dict[str, str]:
    features = stripe.v1.entitlements.features
    ids = {
        feature.lookup_key: feature.id
        for feature in features.list({"archived": False}).auto_paging_iter()
    }
    for key, name in FEATURE_NAMES.items():
        if key not in ids:
            ids[key] = features.create({"lookup_key": key, "name": name}).id
            print(f"Created the feature {key}.")
    return ids


def save_product(stripe: StripeClient, product: str, name: str) -> None:
    products = stripe.v1.products
    found = products.list({"ids": [product]}).data
    if not found:
        products.create({"id": product, "name": name})
        print(f"Created the product {product}.")
    elif not found[0].active or found[0].name != name:
        products.update(product, {"active": True, "name": name})
        print(f"Updated the product {product}.")


def matches(price: Price, plan: Plan) -> bool:
    interval = price.recurring.interval if price.recurring else None
    seats = price.transform_quantity.divide_by if price.transform_quantity else 1
    return (price.lookup_key, price.currency, price.unit_amount, interval, seats) == (
        price_key(plan),
        "usd",
        plan.monthly_cents,
        "month",
        plan.seats_per_price,
    )


def save_price(stripe: StripeClient, plan: Plan) -> None:
    prices = stripe.v1.prices
    active = list(prices.list({"product": product_id(plan), "active": True}).auto_paging_iter())
    current = next((price.id for price in active if matches(price, plan)), None)
    if current is None:
        settings: PriceCreateParams = {
            "product": product_id(plan),
            "currency": "usd",
            "unit_amount": plan.monthly_cents,
            "recurring": {"interval": "month"},
            "lookup_key": price_key(plan),
            "transfer_lookup_key": True,
        }
        if plan.seats_per_price > 1:
            settings["transform_quantity"] = {"divide_by": plan.seats_per_price, "round": "up"}
        current = prices.create(settings).id
        print(f"Created the price {price_key(plan)}.")
    for price in active:
        if price.id != current:
            prices.update(price.id, {"active": False})
            print(f"Retired the old price {price.id}.")


def link_features(stripe: StripeClient, plan: Plan, features: dict[str, str]) -> None:
    links = stripe.v1.products.features
    linked = {
        link.entitlement_feature.lookup_key: link.id
        for link in links.list(product_id(plan)).auto_paging_iter()
    }
    for missing in sorted(plan.features - linked.keys()):
        links.create(product_id(plan), {"entitlement_feature": features[missing]})
        print(f"Added {missing} to {plan.name}.")
    for extra in sorted(linked.keys() - plan.features):
        links.delete(product_id(plan), linked[extra])
        print(f"Removed {extra} from {plan.name}.")


def save_cards(stripe: StripeClient) -> str:
    configurations = stripe.v1.payment_method_configurations
    for found in configurations.list({"limit": 100}).auto_paging_iter():
        if found.active and found.name == CARDS:
            return found.id
    cards = configurations.create(
        {"name": CARDS, "card": {"display_preference": {"preference": "on"}}}
    )
    print("Created the settings that only accept cards.")
    return cards.id


def turn_off_link(stripe: StripeClient) -> None:
    configurations = stripe.v1.payment_method_configurations
    for found in configurations.list({"limit": 100}).auto_paging_iter():
        if found.is_default and found.link and found.link.display_preference.value == "on":
            configurations.update(found.id, {"link": {"display_preference": {"preference": "off"}}})
            print("Turned off Link in the default settings.")


def save_portal(stripe: StripeClient, cards: str) -> None:
    portals = stripe.v1.billing_portal.configurations
    features: Any = {name: {"enabled": enabled} for name, enabled in PORTAL_PARTS.items()}
    features["payment_method_update"]["payment_method_configuration"] = cards
    portal = find_portal(stripe)
    if portal is None:
        portals.create({"name": "Evergreen", "features": features, "metadata": PORTAL})
        print("Created the customer portal.")
        return
    current = portal.features.to_dict()
    if not all(wanted.items() <= current[name].items() for name, wanted in features.items()):
        portals.update(portal.id, {"features": features})
        print("Updated the customer portal.")


def create_catalog(stripe: StripeClient) -> None:
    features = save_features(stripe)
    for plan in PAID_PLANS:
        save_product(stripe, product_id(plan), plan.name)
        save_price(stripe, plan)
        link_features(stripe, plan, features)
    save_product(stripe, REFUNDED_PRODUCT, ALREADY_REFUNDED)
    save_portal(stripe, save_cards(stripe))
    turn_off_link(stripe)


def main() -> None:
    create_catalog(connect(ask_for_key()))
    print("The sandbox has every plan and the customer portal.")


if __name__ == "__main__":
    main()
