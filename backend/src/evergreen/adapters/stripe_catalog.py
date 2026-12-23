from typing import TYPE_CHECKING

from evergreen.domain.plans import PAID_PLANS, Plan

if TYPE_CHECKING:
    from stripe import StripeClient

PLAN_OF_PRODUCT = {f"evergreen_{plan.id}": plan for plan in PAID_PLANS}
PORTAL = {"used_by": "evergreen"}


class MissingCatalogError(Exception):
    pass


def product_id(plan: Plan) -> str:
    return f"evergreen_{plan.id}"


def price_key(plan: Plan) -> str:
    return f"evergreen_{plan.id}_monthly"


def price_id(client: StripeClient, plan: Plan) -> str:
    found = client.v1.prices.list({"lookup_keys": [price_key(plan)], "active": True}).data
    if not found:
        raise MissingCatalogError(price_key(plan))
    return found[0].id


def portal_id(client: StripeClient) -> str:
    listed = client.v1.billing_portal.configurations.list({"active": True, "limit": 100})
    for configuration in listed.auto_paging_iter():
        marks = configuration.metadata.to_dict() if configuration.metadata else {}
        if marks.items() >= PORTAL.items():
            return configuration.id
    raise MissingCatalogError("customer portal")
