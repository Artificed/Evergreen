import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import wraps
from threading import Timer
from typing import Any, Protocol

from evergreen.log import log_failure, logger

START_CHECK = {"check": "start"}
LAST_MOMENT_SECONDS = 0.5


class RemainingTime(Protocol):
    def get_remaining_time_in_millis(self) -> int: ...


type Handler[Event, Context] = Callable[[Event, Context], Any]


@contextmanager
def deadline(context: RemainingTime) -> Iterator[None]:
    seconds = context.get_remaining_time_in_millis() / 1000 - LAST_MOMENT_SECONDS
    timer = Timer(seconds, logger.error, ["Ran out of time"])
    timer.daemon = True
    timer.start()
    try:
        yield
    finally:
        timer.cancel()


def entry[Event, Context: RemainingTime](
    correlation_id_path: str | None = None,
) -> Callable[[Handler[Event, Context]], Handler[Event, Context]]:
    def decorate(handle: Handler[Event, Context]) -> Handler[Event, Context]:
        @logger.inject_lambda_context(correlation_id_path=correlation_id_path, clear_state=True)
        @wraps(handle)
        def run(event: Event, context: Context) -> Any:  # noqa: ANN401
            if event == START_CHECK:
                return {"release": os.environ["RELEASE"]}
            with deadline(context):
                try:
                    return handle(event, context)
                except Exception as error:
                    log_failure("Stopped with an error", error)
                    raise

        return run

    return decorate
