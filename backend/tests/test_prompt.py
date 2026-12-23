import json
from dataclasses import asdict
from hashlib import sha256

from evergreen.assistant.prompt import POLICY, SYSTEM, VERSION, ask, correct
from evergreen.assistant.tools import TOOLS
from evergreen.domain.plans import PLANS

VERSIONS = {1: "793f410fb4f9d1fc"}


def test_a_changed_prompt_gets_a_new_version() -> None:
    shape = json.dumps(
        [SYSTEM, ask("facts", "question"), correct(["mistake"]), *map(asdict, TOOLS)]
    )
    assert VERSIONS[VERSION] == sha256(shape.encode()).hexdigest()[:16]
    assert max(VERSIONS) == VERSION


def test_the_rules_come_from_the_code() -> None:
    assert "$" not in POLICY.replace("$0.00", "").replace("$10.00", "").replace("$30.00", "")
    assert all(f"- {plan.name} costs" in POLICY for plan in PLANS.values())
    assert "A refund is possible within 14 days of a payment." in POLICY
    assert "starts with a free trial of 7 days" in POLICY
