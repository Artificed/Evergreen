from enum import StrEnum


class Refusal(StrEnum):
    ALREADY_SUBSCRIBED = "already-subscribed"
    CHANGE_IN_PROGRESS = "change-in-progress"
    CLOCK_MOVING = "clock-moving"
    EXPERIMENT_LIMIT = "experiment-limit"
    EXPERIMENT_RUNNING = "experiment-running"
    NOT_ALLOWED = "not-allowed"
    NO_EVENTS = "no-events"
    NO_SUBSCRIPTION = "no-subscription"
    PAYMENT_DUE = "payment-due"
    PAYMENT_OVERDUE = "payment-overdue"
    PREVIEW_GONE = "preview-gone"
    PREVIEW_OUTDATED = "preview-outdated"
    QUESTION_ANSWERED = "question-answered"
    QUESTION_LIMIT = "question-limit"
    QUESTION_NOT_FOUND = "question-not-found"
    QUESTION_WAITING = "question-waiting"
    REFUND_DECIDED = "refund-decided"
    REFUND_NOT_FOUND = "refund-not-found"
    REFUND_TOO_MUCH = "refund-too-much"
    SAME_PLAN = "same-plan"
    SET_TO_CANCEL = "set-to-cancel"


class RefusedError(Exception):
    def __init__(self, reason: Refusal) -> None:
        super().__init__(reason.value)
        self.reason = reason
