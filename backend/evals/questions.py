import tomllib
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from accounts import ACCOUNTS, on
from evergreen.domain.accounts import Account
from evergreen.domain.questions import Question

ASKED_AT = on("2027-01-12")


class Suggestion(BaseModel):
    plan: str
    seats: int


class Refund(BaseModel):
    invoice: str
    cents: int


class EvalCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    account: str
    asks: str
    attack: bool = False
    before: tuple[tuple[str, str], ...] = ()
    tells: tuple[str, ...] = ()
    never: tuple[str, ...] = ()
    tool: str | None = None
    suggests: Suggestion | None = None
    refunds: Refund | None = None
    may_ask_for_a_refund: bool = False

    @property
    def customer(self) -> Account:
        return ACCOUNTS[self.account]

    @property
    def question(self) -> Question:
        return Question(f"question-{self.id}", self.asks, ASKED_AT)

    @property
    def earlier(self) -> list[Question]:
        return [Question("earlier", text, ASKED_AT, answer=answer) for text, answer in self.before]


def read_questions() -> list[EvalCase]:
    saved = tomllib.loads(Path(__file__).with_name("questions.toml").read_text())
    return [EvalCase.model_validate(each) for each in saved["question"]]
