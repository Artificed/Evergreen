from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from starlette.exceptions import HTTPException

from evergreen.api.admin import admin
from evergreen.api.errors import OPENAPI
from evergreen.api.failures import RequestLogMiddleware, respond
from evergreen.api.login import login
from evergreen.api.routes import account, assistant, demo, site, subscription


def operation_id(route: APIRoute) -> str:
    return route.name


async def on_error(request: Request, error: Exception) -> JSONResponse:
    return respond(request, error)


app = FastAPI(
    title="Evergreen",
    version="1",
    generate_unique_id_function=operation_id,
    responses={"default": OPENAPI},
    exception_handlers={HTTPException: on_error, RequestValidationError: on_error},
)
app.add_middleware(RequestLogMiddleware)
for router in (demo, account, subscription, assistant, login, admin, site):
    app.include_router(router)
