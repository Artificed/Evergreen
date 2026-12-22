from evergreen.domain.plans import PAID_PLANS, Plan

PLAN_OF_PRODUCT = {f"evergreen_{plan.id}": plan for plan in PAID_PLANS}


def product_id(plan: Plan) -> str:
    return f"evergreen_{plan.id}"


def price_key(plan: Plan) -> str:
    return f"evergreen_{plan.id}_monthly"
