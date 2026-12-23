import json
import re
from pathlib import Path

import pytest
from asking import PAGE, ask, wait_for

FRONTEND = Path(__file__).parents[2] / "frontend"
HEADERS = json.loads((FRONTEND / "security-headers.json").read_text())
A_YEAR = "public, max-age=31536000, immutable"


@pytest.mark.parametrize("path", ["/", "/account", "/account/plan"])
def test_every_address_leads_to_the_page(path: str) -> None:
    wait_for(lambda: ask(f"{PAGE}{path}").status == 200)

    answer = ask(f"{PAGE}{path}")

    assert (answer.status, answer.headers.get_content_type()) == (200, "text/html")
    assert answer.headers["cache-control"] == "no-cache"
    assert {name: answer.headers[name] for name in HEADERS} == HEADERS


def test_the_files_of_the_page_can_be_kept_for_a_year() -> None:
    files = re.findall(r'(?:src|href)="(/assets/[^"]+)"', ask(PAGE).body.decode())

    kinds = set()
    for file in files:
        answer = ask(f"{PAGE}{file}")
        assert (answer.status, answer.headers["cache-control"]) == (200, A_YEAR)
        kinds.add(answer.headers.get_content_type())

    assert kinds == {"text/css", "text/javascript"}


def test_a_missing_file_isnt_the_page() -> None:
    assert ask(f"{PAGE}/assets/missing.js").status == 403


def test_plain_http_leads_to_https() -> None:
    answer = ask(PAGE.replace("https://", "http://", 1))

    assert (answer.status, answer.headers["location"]) == (301, f"{PAGE}/")
