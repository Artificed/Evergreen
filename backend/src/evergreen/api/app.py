import os

from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute
from pydantic import BaseModel


class Hello(BaseModel):
    message: str
    environment: str
    release: str


v1 = APIRouter(prefix="/v1")


@v1.get("/hello")
async def hello() -> Hello:
    return Hello(
        message="Hello from Evergreen",
        environment=os.environ["ENVIRONMENT"],
        release=os.environ["RELEASE"],
    )


def operation_id(route: APIRoute) -> str:
    return route.name


app = FastAPI(title="Evergreen", version="1", generate_unique_id_function=operation_id)
app.include_router(v1)
