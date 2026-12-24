from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from starlette.exceptions import HTTPException

from evergreen.api.admin import admin
from evergreen.api.errors import PROBLEM_RESPONSE, PROBLEM_SCHEMA
from evergreen.api.failures import RequestLogMiddleware, respond
from evergreen.api.login import login
from evergreen.api.routes import account, assistant, demo, site, subscription


class Api(FastAPI):
    def openapi(self) -> dict[str, Any]:
        document = super().openapi()
        document["components"]["schemas"]["Problem"] = PROBLEM_SCHEMA
        return document


def operation_id(route: APIRoute) -> str:
    return route.name


async def on_error(request: Request, error: Exception) -> JSONResponse:
    return respond(request, error)


app = Api(
    title="Evergreen",
    version="1",
    generate_unique_id_function=operation_id,
    responses={"default": PROBLEM_RESPONSE},
    exception_handlers={HTTPException: on_error, RequestValidationError: on_error},
)
app.add_middleware(RequestLogMiddleware)
for router in (demo, account, subscription, assistant, login, admin, site):
    app.include_router(router)
