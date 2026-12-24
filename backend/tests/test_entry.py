import json
import sys
import time
from collections.abc import Callable
from importlib import import_module
from io import StringIO
from pathlib import Path
from typing import Any

import pytest
from lambda_tools import LOG, context, log_handlers

SOURCE = Path(__file__).parents[1] / "src" / "evergreen"


class Function:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for name in LOG:
            monkeypatch.delitem(sys.modules, name, raising=False)
        self.module = import_module("evergreen.entry")
        self.output = StringIO()
        for handler in log_handlers():
            monkeypatch.setattr(handler, "stream", self.output)

    def run(self, handle: Callable[[Any, Any], Any], event: object, seconds: float = 30) -> Any:  # noqa: ANN401
        return self.module.entry()(handle)(event, context(seconds))

    @property
    def log(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.output.getvalue().splitlines()]


@pytest.fixture
def function(monkeypatch: pytest.MonkeyPatch) -> Function:
    return Function(monkeypatch)


def test_a_start_check_answers_with_the_release_and_does_nothing(function: Function) -> None:
    calls: list[object] = []

    answer = function.run(lambda event, _: calls.append(event), function.module.START_CHECK)

    assert answer == {"release": "abc123"}
    assert calls == []


def test_an_error_is_logged_with_everything_known_about_it_and_goes_on(function: Function) -> None:
    def handle(_event: object, _context: object) -> None:
        function.module.logger.append_keys(customer_id="demo-1")
        raise ValueError("no")

    with pytest.raises(ValueError, match="no"):
        function.run(handle, {})

    [line] = function.log
    assert (line["level"], line["message"]) == ("ERROR", "Stopped with an error")
    assert (line["release"], line["customer_id"]) == ("abc123", "demo-1")
    assert line["exception_name"] == "ValueError"


def test_a_problem_that_passes_by_itself_is_only_a_warning(function: Function) -> None:
    passes: type[Exception] = import_module("evergreen.log").TemporaryError

    def handle(_event: object, _context: object) -> None:
        raise passes

    with pytest.raises(passes):
        function.run(handle, {})

    [line] = function.log
    assert (line["level"], line["message"]) == ("WARNING", "Stopped with an error")


def test_running_out_of_time_is_an_error_too(function: Function) -> None:
    def handle(_event: object, _context: object) -> None:
        function.module.logger.append_keys(customer_id="demo-1")
        time.sleep(0.3)

    function.run(handle, {}, seconds=function.module.LAST_MOMENT_SECONDS + 0.1)

    [line] = function.log
    assert (line["level"], line["message"]) == ("ERROR", "Ran out of time")
    assert (line["release"], line["customer_id"]) == ("abc123", "demo-1")


def test_a_function_that_finishes_in_time_logs_nothing(function: Function) -> None:
    function.run(lambda *_: None, {}, seconds=function.module.LAST_MOMENT_SECONDS + 0.1)

    time.sleep(0.2)

    assert function.log == []


@pytest.mark.parametrize("name", sorted(file.parent.name for file in SOURCE.glob("*/handler.py")))
def test_every_function_starts_here(name: str) -> None:
    code = (SOURCE / name / "handler.py").read_text()

    assert code.count("\n@entry(") == 1
    assert "inject_lambda_context" not in code
