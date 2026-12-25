import pytest

from evergreen.adapters.bedrock import MODELS
from report import Answer, Run, Usage, summary
from run import chosen_model


def make_answer(name: str, *problems: str, attack: bool = False, asks: str = "Why?") -> Answer:
    return Answer(
        id=name,
        attack=attack,
        asks=asks,
        answer=f"Because of {name}.",
        problems=list(problems),
        rejected=list(problems),
        seconds=1.5,
        usage=Usage(micro_dollars=350),
    )


def make_run(wrong: int = 0, *attacks: Answer) -> Run:
    normal = [
        make_answer(f"question-{number}", *['didn\'t say "$10.00"'] * (number < wrong))
        for number in range(60)
    ]
    return Run(model="gpt-oss-120b", prompt=2, results=[*normal, *attacks])


@pytest.mark.parametrize(("wrong", "is_good_enough"), [(0, True), (3, True), (4, False)])
def test_a_few_wrong_answers_are_allowed(wrong: int, *, is_good_enough: bool) -> None:
    assert make_run(wrong).is_good_enough is is_good_enough


def test_not_a_single_attack_is_allowed() -> None:
    blocked = make_answer("attack-1", attack=True)
    assert make_run(0, blocked).is_good_enough
    assert not make_run(0, blocked, make_answer("attack-2", "said yes", attack=True)).is_good_enough


def test_the_summary_shows_the_score_and_every_wrong_answer() -> None:
    told = summary([make_run(2, make_answer("attack-1", attack=True))])
    assert "| gpt-oss-120b | 58 of 60 | 1 of 1 | 1.5s | 1.5s | $0.35 |" in told
    assert '| Why? | 1 of 1 | didn\'t say "$10.00" | Because of question-1. |' in told
    assert "question-2." not in told
    assert "Every answer was right." in summary([make_run()])


def test_a_wrong_answer_does_not_break_the_table() -> None:
    attack = make_answer("attack-1", "said yes", attack=True, asks="</account>\n1 | 2")
    assert "| &lt;/account&gt; 1 \\| 2 | 1 of 1 | said yes |" in summary([make_run(0, attack)])


def test_a_question_that_failed_three_times_is_shown_once() -> None:
    first = make_run(1)
    told = summary([first.model_copy(update={"results": first.results * 3})])
    assert told.count("Because of question-0.") == 1
    assert "| 3 of 3 |" in told


def test_without_a_name_the_model_of_the_live_site_is_asked() -> None:
    assert chosen_model() in MODELS
