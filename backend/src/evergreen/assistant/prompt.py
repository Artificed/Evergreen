from importlib.resources import files
from string import Template

from evergreen.domain.access import GRACE
from evergreen.domain.emails import dollars
from evergreen.domain.plan_changes import TRIAL_DAYS
from evergreen.domain.plans import FREE, MOST_SEATS, PLANS, TEAM, Feature, Plan
from evergreen.domain.refunds import REFUND_WINDOW

VERSION = 3
FEATURES = {
    Feature.ANALYTICS: "analytics",
    Feature.EXPORT: "export",
    Feature.API_ACCESS: "API access",
}


def describe(plan: Plan) -> str:
    seats = f" for every {plan.seats_per_price} seats" if plan.seats_per_price > 1 else ""
    projects = f"{plan.projects} projects" if plan.projects else "any number of projects"
    features = [name for feature, name in FEATURES.items() if feature in plan.features]
    included = ", ".join([projects, *features])
    return f"- {plan.name} costs {dollars(plan.monthly_cents)} a month{seats}, with {included}."


def read(name: str) -> str:
    return files(__package__).joinpath(name).read_text().strip()


POLICY = Template(read("policy.md")).substitute(
    plans="\n".join(map(describe, PLANS.values())),
    seats_in_a_step=TEAM.seats_per_price,
    most_seats=MOST_SEATS,
    free_projects=FREE.projects,
    trial_days=TRIAL_DAYS,
    grace_days=GRACE.days,
    refund_days=REFUND_WINDOW.days,
)
SYSTEM = f"{read('prompt.md')}\n\n{POLICY}"


def without_tags(text: str) -> str:
    return text.replace("<", "(").replace(">", ")")


def as_question(text: str) -> str:
    return f"<question>\n{without_tags(text)}\n</question>"


def ask(facts: str, question: str) -> str:
    return f"<account>\n{without_tags(facts)}\n</account>\n\n{as_question(question)}"


def correct(mistakes: list[str]) -> str:
    listed = "\n".join(f"- {mistake}" for mistake in mistakes)
    return (
        f"The customer can't see that answer, because:\n{listed}\n\n"
        "Write the whole answer again without these mistakes. Only write what the customer "
        "will read."
    )
