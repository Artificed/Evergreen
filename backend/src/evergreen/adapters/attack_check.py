import logging
from typing import TYPE_CHECKING, Any

from botocore.exceptions import BotoCoreError, ClientError

if TYPE_CHECKING:
    from mypy_boto3_bedrock_runtime import BedrockRuntimeClient

ATTACK_SCORE = 0.6
KINDS = ("JAILBREAK", "PROMPT_INJECTION", "PROMPT_LEAKAGE")
CHECKS: Any = {"promptAttack": {"categories": [{"category": kind} for kind in KINDS]}}

logger = logging.getLogger(__name__)


class AttackCheck:
    def __init__(self, client: BedrockRuntimeClient) -> None:
        self._client = client

    def finds_attack(self, text: str) -> bool:
        try:
            found = self._client.invoke_guardrail_checks(
                messages=[{"role": "user", "content": [{"text": text}]}], checks=CHECKS
            )
        except BotoCoreError, ClientError:
            logger.warning("Went on without the attack check", exc_info=True)
            return False
        scores = [each["severityScore"] for each in found["results"]["promptAttack"]["results"]]
        return max(scores, default=0.0) >= ATTACK_SCORE
