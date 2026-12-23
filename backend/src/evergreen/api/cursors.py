import re
from base64 import urlsafe_b64decode, urlsafe_b64encode

from evergreen.api.errors import Problem

POSITION = re.compile(r"[0-9T:.+-]{1,40}#\w{1,255}", re.ASCII)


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
