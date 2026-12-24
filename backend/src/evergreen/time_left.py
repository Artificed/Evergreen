from evergreen.entry import Clock
from evergreen.errors import TemporaryError


class OutOfTimeError(TemporaryError):
    pass


class TimeLeft:
    def __init__(self) -> None:
        self._clock: Clock | None = None

    def follow(self, clock: Clock) -> None:
        self._clock = clock

    def check(self, seconds: float) -> None:
        if self._clock and self._clock.get_remaining_time_in_millis() < seconds * 1000:
            raise OutOfTimeError
