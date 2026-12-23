from collections.abc import Collection
from hashlib import sha256

from fastapi import Request
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from evergreen.api.errors import Problem
from evergreen.api.failures import respond
from evergreen.api.log import logger

SECRET_HEADER = "x-origin-secret"  # noqa: S105
ADDRESS_HEADER = "x-visitor-address"
SAFE_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Strict-Transport-Security": "max-age=63072000; includeSubDomains",
    "X-Content-Type-Options": "nosniff",
}


class OnlyThroughTheSite:
    def __init__(self, app: ASGIApp, secret_hashes: Collection[str]) -> None:
        self.app = app
        self.secret_hashes = secret_hashes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).update(SAFE_HEADERS)
            await send(message)

        headers = Headers(scope=scope)
        secret = headers.get(SECRET_HEADER, "")
        if sha256(secret.encode()).hexdigest() in self.secret_hashes:
            scope["client"] = (headers[ADDRESS_HEADER], 0)
            await self.app(scope, receive, send_with_headers)
            return

        refused = respond(Request(scope), Problem("wrong-address"))
        logger.warning("Refused a request that went around the site")
        await refused(scope, receive, send_with_headers)
