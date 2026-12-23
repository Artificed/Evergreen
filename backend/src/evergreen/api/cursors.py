import re
from base64 import urlsafe_b64decode, urlsafe_b64encode
from typing import Annotated

from fastapi import Query

from evergreen.api.errors import Problem

Limit = Annotated[int, Query(ge=1, le=100)]
Cursor = Annotated[str | None, Query(max_length=400)]

POSITION = re.compile(r"([\w-]{1,255}#)?[0-9T:.+-]{1,40}#[\w-]{1,255}", re.ASCII)


def to_cursor(position: str | None) -> str | None:
    return urlsafe_b64encode(position.encode()).decode().rstrip("=") if position else None


def to_position(cursor: str | None) -> str | None:
    if cursor is None:
        return None
    try:
        position = urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
    except ValueError:
        position = ""
    if not POSITION.fullmatch(position):
        error = {"field": "query.cursor", "message": "Use the next_cursor of the page before."}
        raise Problem("invalid-request", errors=[error])
    return position
