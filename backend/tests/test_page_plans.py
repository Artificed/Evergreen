import json
from dataclasses import asdict
from pathlib import Path

from evergreen.domain.plan_changes import TRIAL_DAYS
from evergreen.domain.plans import PLANS

PAGE = Path(__file__).parents[2] / "frontend/src/plans/plans.json"


def test_the_page_shows_the_same_plans_and_prices() -> None:
    plans = [{**asdict(plan), "features": sorted(plan.features)} for plan in PLANS.values()]
    assert json.loads(PAGE.read_text()) == {"trial_days": TRIAL_DAYS, "plans": plans}
