import json
import re
from pathlib import Path

import pytest
from http_client import PAGE, request, wait_until

FRONTEND = Path(__file__).parents[2] / "frontend"
HEADERS = json.loads((FRONTEND / "security-headers.json").read_text())
A_YEAR = "public, max-age=31536000, immutable"


@pytest.mark.parametrize("path", ["/", "/account", "/account/plan"])
def test_every_address_leads_to_the_page(path: str) -> None:
    wait_until(lambda: request(f"{PAGE}{path}").status == 200)

    response = request(f"{PAGE}{path}")

    assert (response.status, response.headers.get_content_type()) == (200, "text/html")
    assert response.headers["cache-control"] == "no-cache"
    assert {name: response.headers[name] for name in HEADERS} == HEADERS


def test_the_files_of_the_page_can_be_kept_for_a_year() -> None:
    files = re.findall(r'(?:src|href)="(/assets/[^"]+)"', request(PAGE).body.decode())

    kinds = set()
    for file in files:
        response = request(f"{PAGE}{file}")
        assert (response.status, response.headers["cache-control"]) == (200, A_YEAR)
        kinds.add(response.headers.get_content_type())

    assert kinds == {"text/css", "text/javascript"}


def test_a_missing_file_isnt_the_page() -> None:
    assert request(f"{PAGE}/assets/missing.js").status == 403


def test_plain_http_leads_to_https() -> None:
    response = request(PAGE.replace("https://", "http://", 1))

    assert (response.status, response.headers["location"]) == (301, f"{PAGE}/")
