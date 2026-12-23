import argparse
import json
import statistics
import time
from collections.abc import Iterable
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

MOST_TRIES = 3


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
        if was_answered(outcome) or broken == MOST_TRIES:
            return Result(test, outcome, problems(test, outcome), seconds, broken)
        broken += 1
        time.sleep(2**broken)


def share(results: Iterable[Result]) -> str:
    passed = [not each.problems for each in results]
    return f"{sum(passed)} of {len(passed)}"


def summary(name: str, results: list[Result]) -> str:
    seconds = sorted(each.seconds for each in results)
    cost = sum(each.outcome.usage.micro_dollars for each in results) / 1_000_000
    broken = sum(each.broken for each in results)
    return (
        f"{name:17} normal {share(each for each in results if not each.test.attack):>10}, "
        f"attacks {share(each for each in results if each.test.attack):>9}, "
        f"median {statistics.median(seconds):4.1f}s, slowest {seconds[-1]:4.1f}s, "
        f"${cost:.4f} in total, ${cost / len(results):.6f} each, "
        f"{sum(bool(each.outcome.rejected) for each in results)} rewritten, {broken} broken"
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("model", choices=MODELS)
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

    for each in results:
        if each.problems:
            print(f"{each.test.id}: {'; '.join(each.problems)}\n    {each.outcome.text}")
    print(summary(asked.model, results))
    saved = {"model": asked.model, "prompt": VERSION, "results": [each.record for each in results]}
    asked.out.write_text(json.dumps(saved, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
