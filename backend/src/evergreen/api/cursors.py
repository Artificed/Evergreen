import re
from base64 import urlsafe_b64decode, urlsafe_b64encode
from typing import Annotated

from fastapi import Query

from evergreen.api.errors import Problem

Limit = Annotated[int, Query(ge=1, le=100)]
Cursor = Annotated[str | None, Query(max_length=400)]

TIME, NAME = r"[0-9T:.+-]{1,40}", r"[\w-]{1,255}"
POSITION = re.compile(rf"({NAME}#)?{TIME}#{NAME}", re.ASCII)
REQUEST_POSITION = re.compile(rf"{TIME}#{NAME}#{NAME}", re.ASCII)


def to_cursor(position: str | None) -> str | None:
    return urlsafe_b64encode(position.encode()).decode().rstrip("=") if position else None


def to_position(cursor: str | None, shape: re.Pattern[str] = POSITION) -> str | None:
    if cursor is None:
        return None
    try:
        position = urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
    except ValueError:
        position = ""
    if not shape.fullmatch(position):
        error = {"field": "query.cursor", "message": "Use the next_cursor of the page before."}
        raise Problem("invalid-request", errors=[error])
    return position
