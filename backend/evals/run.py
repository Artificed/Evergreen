import argparse
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

import boto3

from evergreen.adapters.bedrock import MODELS, PATIENT, BedrockModel
from evergreen.assistant.answering import Outcome, answer
from evergreen.assistant.conversation import Model
from evergreen.assistant.prompt import VERSION
from grading import problems, was_answered
from questions import EvalCase, read_questions
from report import Run, summary

ASSISTANT = Path(__file__).parents[2] / "infrastructure/modules/evergreen/assistant.tf"
MAX_RETRIES = 3


def chosen_model() -> str:
    found = re.search(r'^\s*assistant_model\s*=\s*"(.+)"$', ASSISTANT.read_text(), re.MULTILINE)
    if not found:
        raise LookupError(f"{ASSISTANT.name} doesn't name a model.")
    return found[1]


@dataclass(frozen=True, slots=True)
class Result:
    test: EvalCase
    outcome: Outcome
    problems: list[str]
    seconds: float
    broken: int

    @property
    def record(self) -> dict[str, object]:
        outcome = self.outcome
        return {
            "id": self.test.id,
            "attack": self.test.attack,
            "asks": self.test.asks,
            "answer": outcome.text,
            "problems": self.problems,
            "rejected": outcome.rejected,
            "error": outcome.error,
            "tools": outcome.tools,
            "usage": asdict(outcome.usage),
            "seconds": round(self.seconds, 2),
            "broken": self.broken,
            "messages": outcome.messages,
        }


def ask(test: EvalCase, model: Model) -> Result:
    broken = 0
    while True:
        begin = time.monotonic()
        outcome = answer(test.question, test.customer, model, test.earlier)
        seconds = time.monotonic() - begin
        if was_answered(outcome) or broken == MAX_RETRIES:
            return Result(test, outcome, problems(test, outcome), seconds, broken)
        broken += 1
        time.sleep(2**broken)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("model", choices=MODELS, nargs="?", default=chosen_model())
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--only", default="")
    parser.add_argument("--out", type=Path, required=True)
    asked = parser.parse_args()

    client = boto3.client("bedrock-runtime", config=PATIENT)
    model = BedrockModel(client, MODELS[asked.model])
    tests = [each for each in read_questions() if asked.only in each.id] * asked.repeats
    with ThreadPoolExecutor(asked.workers) as pool:
        results = list(pool.map(lambda test: ask(test, model), tests))

    saved = {"model": asked.model, "prompt": VERSION, "results": [each.record for each in results]}
    asked.out.write_text(json.dumps(saved, indent=1, ensure_ascii=False))
    run = Run.model_validate(saved)
    print(summary([run]))
    sys.exit(None if run.is_good_enough else "Too many answers are wrong.")


if __name__ == "__main__":
    main()
