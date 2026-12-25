import sys
from importlib import import_module

import pytest
from lambda_tools import LOG, capture_log, log_lines


def test_every_line_says_which_release_wrote_it(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in LOG:
        monkeypatch.delitem(sys.modules, name, raising=False)
    module = import_module("evergreen.log")
    output = capture_log(monkeypatch, module)

    module.logger.append_keys(customer="demo-1")
    module.logger.info("Did something")
    module.logger.clear_state()
    module.logger.info("Did something else")

    lines = log_lines(output)
    assert [line["release"] for line in lines] == ["abc123", "abc123"]
    assert ["customer" in line for line in lines] == [True, False]
