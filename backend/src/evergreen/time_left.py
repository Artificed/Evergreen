from evergreen.entry import RemainingTime
from evergreen.errors import TemporaryError


class OutOfTimeError(TemporaryError):
    pass


class TimeLeft:
    def __init__(self) -> None:
        self._context: RemainingTime | None = None

    def follow(self, context: RemainingTime) -> None:
        self._context = context

    def check(self, seconds: float) -> None:
        if self._context and self._context.get_remaining_time_in_millis() < seconds * 1000:
            raise OutOfTimeError
