import json
import sys
from io import StringIO

import pytest
from lambda_tools import LOG, log_handlers


def test_every_line_says_which_release_wrote_it(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in LOG:
        monkeypatch.delitem(sys.modules, name, raising=False)
    output = StringIO()
    for handler in log_handlers():
        monkeypatch.setattr(handler, "stream", output)
    logger = sys.modules["evergreen.log"].logger

    logger.append_keys(customer="demo-1")
    logger.info("Did something")
    logger.clear_state()
    logger.info("Did something else")

    lines = [json.loads(line) for line in output.getvalue().splitlines()]
    assert [line["release"] for line in lines] == ["abc123", "abc123"]
    assert ["customer" in line for line in lines] == [True, False]
